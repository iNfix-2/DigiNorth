"""The shared mailbox: read, write and sort the mail sent to one DigiNorth address."""
import base64
import os
import re
from email.utils import getaddresses, parseaddr
from html.parser import HTMLParser
from io import BytesIO
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import requests
import resend
from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import Count, Q
from django.db.models.functions import Substr
from django.http import FileResponse, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from config.accounts.models import EmailIdentity
from config.dashboard.layout import workspace_context
from .mail_tools import TOOLS, WORDS, calendar_month, entry_rows
from .models import MailContact, MailFolder, MailRule, SharedMail
from .templatetags.ui import said

ADDRESS = "admin@diginorth.net"

FOLDERS = {"inbox": ("Inbox", "inbox"), "flagged": ("Flagged", "flag"), "drafts": ("Drafts", "square-pen"), "scheduled": ("Scheduled", "clock"),
           "sent": ("Sent", "send"), "outbox": ("Outbox", "hourglass"), "archive": ("Archive", "archive"), "trash": ("Trash", "trash-2")}
NOTES = {
    "outbox": "We could not confirm that these were sent. Open one to try again.",
    "scheduled": "These go out by themselves at the time shown.",
}
TITLES = {"new": "New message", "reply": "Reply", "replyall": "Reply to everyone", "forward": "Forward", "edit": "Draft"}


class Addresses(forms.CharField):
    allow_incomplete = False

    def clean(self, value):
        raw = super().clean(value)
        values = list(dict.fromkeys(part.strip() for part in raw.replace(";", ",").split(",") if part.strip()))
        if not self.allow_incomplete:
            for address in values:
                try:
                    validate_email(address)
                except forms.ValidationError:
                    raise forms.ValidationError("Check this address: %(address)s", params={"address": address})
        if len(values) > 30:
            raise forms.ValidationError("Use at most 30 addresses per field.")
        return values


class Compose(forms.Form):
    to = Addresses(required=False, label="To", help_text="Separate addresses with commas.", widget=forms.TextInput(attrs={"list": "mail-contacts"}))
    cc = Addresses(required=False, label="Cc", widget=forms.TextInput(attrs={"list": "mail-contacts"}))
    bcc = Addresses(required=False, label="Bcc", widget=forms.TextInput(attrs={"list": "mail-contacts"}))
    subject = forms.CharField(max_length=255, required=False)
    message = forms.CharField(max_length=100000, required=False, widget=forms.Textarea(attrs={"rows": 12}))
    scheduled = forms.DateTimeField(required=False, label="Send later", widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"))
    attachment = forms.FileField(required=False, label="Attach a file", help_text="One file, up to 2 MB.")
    key = forms.UUIDField(widget=forms.HiddenInput)

    def clean_attachment(self):
        upload = self.cleaned_data.get("attachment")
        if upload and upload.size > 2 * 1024 * 1024:
            raise forms.ValidationError("Choose a file under 2 MB.")
        return upload


class Words(HTMLParser):
    """Collects the words of an email written in HTML, with line breaks where its design had them."""
    PARAGRAPHS = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "table", "ul", "ol", "blockquote"}
    LINES = {"div", "tr", "li", "hr"}
    UNSEEN = {"style", "script", "title"}

    def __init__(self):
        super().__init__()
        self.parts, self.breaks, self.unseen, self.link = [], 2, 0, ""

    def end_line(self, breaks):
        """One break ends the line, two leave an empty line as well. Never more than that."""
        if breaks > self.breaks:
            self.parts.append("\n" * (breaks - self.breaks))
            self.breaks = breaks

    def handle_starttag(self, tag, attrs):
        if tag in self.UNSEEN:
            self.unseen += 1
        elif tag in self.PARAGRAPHS or tag in self.LINES:
            self.end_line(2 if tag in self.PARAGRAPHS else 1)
            if tag == "li":
                self.handle_data("• ")
        elif tag == "br":
            self.end_line(min(2, self.breaks + 1))
        elif tag in ("td", "th"):
            self.handle_data(" ")
        elif tag == "a":
            address = dict(attrs).get("href") or ""
            self.link = address if address.startswith(("http://", "https://")) else ""

    def handle_endtag(self, tag):
        if tag in self.UNSEEN:
            self.unseen = max(0, self.unseen - 1)
        elif tag in self.PARAGRAPHS or tag in self.LINES:
            self.end_line(2 if tag in self.PARAGRAPHS else 1)
        elif tag == "a" and self.link:
            if self.link not in "".join(self.parts[-4:]):
                self.handle_data(f" ({self.link}) ")
            self.link = ""

    def handle_data(self, data):
        text = re.sub(r"\s+", " ", data)
        if self.breaks:
            text = text.lstrip()
        if text and not self.unseen:
            self.parts.append(text)
            self.breaks = 0


def body_text(body):
    """An email as plain words. Some senders only provide HTML, which nobody wants to read as code."""
    if not re.search(r"<(?:!doctype html|html|body|div|table|p|br|span|a)\b", body, re.I):
        return body.strip()
    words = Words()
    words.feed(body)
    words.close()
    return re.sub(r" *\n *", "\n", re.sub(r" {2,}", " ", "".join(words.parts))).strip()


def known_names(addresses):
    """Names for these addresses: your own contacts first, then people with a DigiNorth account."""
    names = {identity.email.lower(): identity.user.get_full_name()
             for identity in EmailIdentity.objects.filter(email__in=addresses).select_related("user")}
    names.update((contact.email.lower(), contact.name) for contact in MailContact.objects.filter(email__in=addresses))
    return names


def others_on(mail):
    """Everyone else on the message, for Reply all."""
    return list(dict.fromkeys(a for a in mail.cc + mail.recipients if a.lower() not in (ADDRESS, mail.address.lower())))


def compose_initial(mail, mode):
    data = {"key": uuid4()}
    if not mail:
        return data
    if mode == "edit" and mail.folder in ("drafts", "outbox"):
        return dict(key=mail.key, to=", ".join(mail.recipients or [mail.address]), cc=", ".join(mail.cc),
                    bcc=", ".join(mail.bcc), subject=mail.subject, message=mail.body, scheduled=mail.scheduled)
    if mode in ("reply", "replyall", "forward"):
        prefix = "Fwd: " if mode == "forward" else "Re: "
        data["subject"] = mail.subject if mail.subject.lower().startswith(prefix.strip().lower()) else prefix + mail.subject
        sent = timezone.localtime(mail.created)
        data["message"] = f"\n\nOn {sent.day} {sent:%B %Y}, {mail.address} wrote:\n\n{body_text(mail.body)}"
        if mode != "forward":
            data["to"] = mail.address
        if mode == "replyall":
            data["cc"] = ", ".join(others_on(mail))
    return data


def save_message(form, actor, sending, parent=None):
    d = form.cleaned_data
    with transaction.atomic():
        mail, created = SharedMail.objects.select_for_update().get_or_create(key=d["key"],
            defaults={"author":actor.identity,"folder":"drafts"})
        if mail.author_id is None:
            raise PermissionDenied
        if mail.provider_id:
            return mail
        if mail.folder not in ("drafts","outbox"):
            raise PermissionDenied
        if mail.folder == "drafts":
            mail.recipients, mail.cc, mail.bcc = d["to"], d["cc"], d["bcc"]
            mail.address = next(iter(d["to"]), "")[:320]
            mail.subject, mail.body = d["subject"], d["message"]
            if d["attachment"]:
                mail.filename = os.path.basename(d["attachment"].name)[:200]
                mail.attachment = d["attachment"].read()
            mail.scheduled = d["scheduled"]
            if parent:
                mail.thread = parent.thread or parent.key
            mail.unread = False
            mail.folder = "outbox" if sending else "drafts"
            mail.save()
        elif not sending:
            raise forms.ValidationError("An outgoing message cannot be saved as a draft.")
    if sending:
        resend.api_key = settings.RESEND_API_KEY
        payload = {"from":f"DigiNorth <{ADDRESS}>","reply_to":ADDRESS,"to":mail.recipients or [mail.address],
                   "subject":mail.subject,"text":mail.body}
        for field in ("cc","bcc"):
            if getattr(mail,field):
                payload[field] = getattr(mail,field)
        if mail.scheduled:
            payload["scheduled_at"] = mail.scheduled.isoformat()
        payload["headers"] = {"Message-ID":f"<{mail.key}@diginorth.net>"}
        if parent and parent.internet_id:
            payload["headers"]["In-Reply-To"] = parent.internet_id
            payload["headers"]["References"] = parent.internet_id
        if mail.filename:
            payload["attachments"] = [{"filename":mail.filename,"content":base64.b64encode(mail.attachment).decode()}]
        receipt = resend.Emails.send(payload, {"idempotency_key":str(mail.key)})
        SharedMail.objects.filter(pk=mail.pk,folder="outbox").update(folder="scheduled" if mail.scheduled else "sent",provider_id=receipt["id"],internet_id=payload["headers"]["Message-ID"],unread=False)
        mail.refresh_from_db()
    return mail


def mail_rows(page):
    """The messages in a folder: who, what it is about, how it starts, and when."""
    names = known_names([mail.address for mail in page])
    for mail in page:
        person = names.get(mail.address.lower()) or mail.address
        mail.who = person if mail.author_id is None else f"To {person}" if person else "No recipient yet"
        mail.snippet = " ".join(body_text(mail.start).split())[:120]
        mail.when = mail.scheduled if mail.folder == "scheduled" and mail.scheduled else mail.created
        mail.mode = "edit" if mail.folder in ("drafts", "outbox") else None
    return page


def folder_links(custom, current):
    """Every folder with its icon, and a count where a number helps: unread mail, unfinished drafts, unsent mail."""
    counts = {row["folder"]: row for row in SharedMail.objects.values("folder").annotate(
        total=Count("pk"), unread=Count("pk", filter=Q(unread=True))).order_by()}
    links = [(key, name, icon) for key, (name, icon) in FOLDERS.items()] + [(f"f{folder.pk}", folder.name, "folder") for folder in custom]
    for key, name, icon in links:
        count = counts.get(key, {"total": 0, "unread": 0})
        number = count["total"] if key in ("drafts", "scheduled", "outbox") else 0 if key in ("sent", "archive", "trash", "flagged") else count["unread"]
        yield {"key": key, "name": name, "icon": icon, "count": number, "current": key == current,
               "count_label": "unread" if key == "inbox" or key not in FOLDERS else "waiting"}


def incoming_file(mail, wanted):
    """Fetch an attachment from the mail provider, which keeps the files of incoming mail."""
    part = next((f for f in mail.incoming_files if f.get("id") == wanted), None)
    if not part:
        return HttpResponse(status=404)
    token = os.environ.get("DIGINORTH_RECEIVING_API_KEY") or settings.RESEND_API_KEY
    meta = requests.get(f"https://api.resend.com/emails/receiving/{mail.key}/attachments/{UUID(part['id'])}",
                        headers={"Authorization": "Bearer " + token}, timeout=10)
    if not meta.ok:
        return HttpResponse("File unavailable", status=502)
    link = meta.json().get("download_url", "")
    parsed = urlsplit(link)
    if parsed.scheme != "https" or not (parsed.hostname or "").endswith((".resend.com", ".resend.app", ".amazonaws.com", ".cloudfront.net")):
        return HttpResponse("File unavailable", status=502)
    blob = requests.get(link, timeout=20, stream=True, allow_redirects=False)
    if blob.status_code != 200:
        blob.close()
        return HttpResponse("File unavailable", status=502)
    return FileResponse(blob.raw, as_attachment=True, filename=os.path.basename(part.get("filename") or "attachment"),
                        content_type="application/octet-stream")


def act_on_message(request, action, target, codes):
    """Flag, mark, move or put away one message, then go back to the list."""
    back = request.GET.copy()
    for key in ("item", "compose"):
        back.pop(key, None)
    with transaction.atomic():
        row = get_object_or_404(SharedMail.objects.select_for_update().defer("attachment"), pk=request.POST.get("item"))
        if action == "move":
            if row.folder in ("outbox", "scheduled", "drafts") or target not in codes:
                return HttpResponse("Invalid folder move", status=400)
            row.folder = target
            done = f"Moved to {codes[target]}."
        elif action == "flag":
            row.flagged = not row.flagged
            done = "Flagged." if row.flagged else "Flag removed."
            back["item"] = row.pk
        elif action == "read":
            row.unread = not row.unread
            done = "Marked as unread." if row.unread else "Marked as read."
        elif row.folder in ("outbox", "scheduled"):
            done = ""
        elif action == "restore":
            row.folder = row.original_folder or ("sent" if row.author_id else "inbox")
            row.original_folder = ""
            done = f"Moved back to {codes.get(row.folder) or FOLDERS.get(row.folder, ('its folder',))[0]}."
        else:
            if row.folder not in ("archive", "trash"):
                row.original_folder = row.folder
            row.folder = action
            done = f"Moved to {FOLDERS[action][0]}."
        row.save(update_fields=["flagged", "unread", "original_folder", "folder"])
    if done:
        messages.success(request, done)
    return redirect(f"{request.path}?{back.urlencode()}" if back else request.path)


def tool_page(request, context, tool):
    """Contacts, calendar, folders or rules: the list, with one form beside it."""
    model, form_class, order = TOOLS[tool]
    heading, intro, noun, nothing = WORDS[tool]
    here = f"{request.path}?tool={tool}"
    entry = get_object_or_404(model, pk=request.GET["edit"]) if request.GET.get("edit", "").isdigit() else None
    form = form_class(request.POST or None, instance=entry)
    if request.method == "POST" and request.POST.get("action") == "remove" and entry:
        with transaction.atomic():
            if tool == "folders":
                code = f"f{entry.pk}"
                SharedMail.objects.filter(folder=code).update(folder="archive")
                SharedMail.objects.filter(original_folder=code).update(original_folder="archive")
            entry.delete()
        messages.success(request, f"{noun.capitalize()} removed.")
        return redirect(here)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"{noun.capitalize()} saved.")
        return redirect(here)
    entries = model.objects.order_by(order)
    past = []
    if tool == "calendar":
        past = entry_rows(tool, entries.filter(ends__lt=timezone.now()).order_by("-starts")[:20])
        context["grid"] = calendar_month(request.GET.get("month", ""), entries)
        entries = entries.filter(ends__gte=timezone.now())
    elif tool == "rules":
        entries = entries.select_related("target")
        context["needs_folder"] = not MailFolder.objects.exists()
    warning = "Its messages move to Archive, and its sorting rules are removed." if tool == "folders" else ""
    return render(request, "operations/mail_tool.html", {
        **context, "heading": heading, "intro": intro, "noun": noun, "nothing": nothing, "tool": tool, "form": form, "entry": entry,
        "rows": entry_rows(tool, entries), "past": past, "warning": warning,
    })


@never_cache
@login_required
@require_http_methods(["GET","POST"])
def mailbox(request):
    context = workspace_context(request)
    actor = context and context["workspace"]
    if not actor or actor.identity.development_only or actor.role != "management" or actor.scope != "ecosystem":
        raise PermissionDenied
    context = {**context, "operations_page": True, "active_nav": "Mail"}
    tool = request.GET.get("tool")
    if tool in TOOLS:
        return tool_page(request, context, tool)
    custom = list(MailFolder.objects.order_by("name"))
    codes = {f"f{f.pk}": f.name for f in custom}
    folder = request.GET.get("folder", "inbox")
    if folder not in FOLDERS and folder not in codes:
        folder = "inbox"
    selected = request.GET.get("item")
    mail = get_object_or_404(SharedMail, pk=selected) if selected and selected.isdecimal() else None
    if mail and request.GET.get("download") and mail.filename:
        return FileResponse(BytesIO(mail.attachment), as_attachment=True, filename=mail.filename, content_type="application/octet-stream")
    if mail and request.GET.get("file"):
        return incoming_file(mail, request.GET["file"])
    mode = request.GET.get("compose", "")
    action, _, target = request.POST.get("action", "send").partition(":")
    if request.method == "POST" and action in ("archive", "trash", "restore", "flag", "read", "move"):
        return act_on_message(request, action, target, codes)
    initial = compose_initial(mail, mode)
    if mode == "new" and request.GET.get("to"):
        initial["to"] = request.GET["to"]
    form = Compose(request.POST if request.method == "POST" else None, request.FILES or None, initial=initial)
    form.fields["scheduled"].help_text = f"Leave this empty to send it now. Times are {timezone.localtime():%Z}."
    if action in ("autosave", "draft"):
        for name in ("to", "cc", "bcc"):
            form.fields[name].allow_incomplete = True
    if request.method == "POST" and form.is_valid():
        sending = action not in ("draft", "autosave")
        if sending and form.cleaned_data["scheduled"] and form.cleaned_data["scheduled"] <= timezone.now():
            form.add_error("scheduled", "Choose a future date and time.")
        elif sending and not all(form.cleaned_data[k] for k in ("to", "subject", "message")):
            form.add_error(None, "Add a recipient, a subject and a message before you send.")
        else:
            try:
                saved = save_message(form, actor, sending, mail if mode in ("reply", "replyall") else None)
            except PermissionDenied:
                raise
            except Exception:
                waiting = SharedMail.objects.filter(key=form.cleaned_data["key"], folder="outbox").first() if sending else None
                if waiting:  # The page it opens explains what happened.
                    return redirect(f"{request.path}?folder=outbox&item={waiting.pk}&compose=edit")
                form.add_error(None, "This could not be saved. Please try again.")
            else:
                if action == "autosave":
                    return JsonResponse({"saved": saved.folder == "drafts", "id": saved.pk})
                messages.success(request, "Draft saved." if not sending else said(saved.scheduled, "Your message will go out") + "." if saved.scheduled else "Message sent.")
                return redirect(request.path + "?folder=" + saved.folder)
    if action == "autosave" and request.method == "POST":
        return JsonResponse({"saved": False}, status=400)
    composing = bool(mode or form.errors)
    if mail and mail.unread and not composing:
        SharedMail.objects.filter(pk=mail.pk).update(unread=False)
        mail.unread = False
    items = SharedMail.objects.defer("attachment", "body").annotate(start=Substr("body", 1, 3000))
    items = items.filter(flagged=True).exclude(folder="trash") if folder == "flagged" else items.filter(folder=folder)
    q = request.GET.get("q", "").strip()[:200]
    if q:
        items = items.filter(Q(subject__icontains=q) | Q(address__icontains=q) | Q(body__icontains=q))
    page = mail_rows(Paginator(items.order_by("-created", "-pk"), 30).get_page(request.GET.get("page")))
    keep = request.GET.copy()
    for key in ("page", "item", "compose", "to"):
        keep.pop(key, None)
    sealed = mode == "edit" and mail is not None and mail.folder == "outbox"
    if composing:
        if sealed:
            for name in ("to", "cc", "bcc", "subject", "message"):
                form.fields[name].widget.attrs["readonly"] = True
            form.fields["to"].help_text = ""
        elif not form.errors:
            form.fields["message" if mode in ("reply", "replyall") else "to"].widget.attrs["autofocus"] = True
        context |= {"contacts": MailContact.objects.order_by("name"), "attached": mail.filename if mail and mode == "edit" else ""}
    if mail:
        around = mail.thread or mail.key
        thread = SharedMail.objects.filter(Q(thread=around) | Q(key=around)).exclude(pk=mail.pk).exclude(folder="trash").defer("attachment").order_by("created")
        names = known_names([mail.address, *(item.address for item in thread)])
        for item in (mail, *thread):
            item.who = names.get(item.address.lower()) or item.address
            item.text = body_text(item.body)
        context |= {"thread": thread, "others": others_on(mail)}
    return render(request, "operations/shared_mail.html", {
        **context, "heading": "Shared mailbox", "intro": ADDRESS, "folder": folder, "folder_label": codes.get(folder) or FOLDERS[folder][0],
        "folders": list(folder_links(custom, folder)), "custom": custom, "note": NOTES.get(folder), "page": page, "query": keep.urlencode(), "q": q,
        "selected": mail, "composing": composing, "sealed": sealed, "form": form, "compose_title": TITLES.get(mode, TITLES["new"]) if not sealed else "Not sent yet",
    })


def receive(data):
    addresses = {addr.lower() for _,addr in getaddresses(data.get("to") or [])}
    if ADDRESS not in addresses:
        return
    key = UUID(data["email_id"])
    if SharedMail.objects.filter(key=key).exists():
        return
    token=os.environ.get("DIGINORTH_RECEIVING_API_KEY") or settings.RESEND_API_KEY
    response=requests.get(f"https://api.resend.com/emails/receiving/{key}",
        headers={"Authorization":"Bearer "+token},timeout=10)
    response.raise_for_status()
    email=response.json()
    if email["id"]!=str(key) or ADDRESS not in {a.lower() for _,a in getaddresses(email.get("to") or [])}:
        raise ValueError("Recipient mismatch")
    headers={k.lower():v for k,v in (email.get("headers") or {}).items()}
    ref=headers.get("in-reply-to","")
    parent=SharedMail.objects.filter(internet_id=ref).first() if ref else None
    sender=parseaddr(email["from"])[1]
    rule=MailRule.objects.filter(sender__iexact=sender).order_by("pk").first()
    SharedMail.objects.get_or_create(key=key, defaults=dict(folder=f"f{rule.target_id}" if rule else "inbox",
        incoming_files=email.get("attachments") or data.get("attachments") or [], internet_id=(email.get("message_id") or headers.get("message-id",""))[:512],
        thread=(parent.thread or parent.key) if parent else None,provider_id=str(key),
        recipients=email.get("to") or [],cc=email.get("cc") or [],address=parseaddr(email["from"])[1],subject=email.get("subject","")[:255],
        body=email.get("text") or email.get("html") or ""))
