"""The shared mailbox: read, write and sort the mail sent to one DigiNorth address."""
import os
import re
from email.utils import getaddresses, parseaddr
from html.parser import HTMLParser
from io import BytesIO
from urllib.parse import urlsplit
from uuid import UUID

import requests
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Q
from django.http import FileResponse, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.templatetags.static import static
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from config.accounts.models import EmailIdentity
from config.dashboard.layout import workspace_context
from .mail_tools import TOOLS, WORDS, calendar_month, entry_rows
from .models import MailContact, MailDelivery, MailFolder, MailRule, SharedMail

ADDRESS = "admin@diginorth.net"

FOLDERS = {"inbox": ("Inbox", "inbox"), "flagged": ("Flagged", "flag"), "drafts": ("Drafts", "square-pen"), "scheduled": ("Scheduled", "clock"),
           "sent": ("Sent", "send"), "outbox": ("Outbox", "hourglass"), "archive": ("Archive", "archive"), "trash": ("Trash", "trash-2")}
NOTES = {
    "outbox": "We could not confirm that these were sent. Open one to try again.",
    "scheduled": "These go out by themselves at the time shown.",
}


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
@require_http_methods(["GET", "POST"])
def mailbox(request):
    """The mail workspace. Contacts, the calendar, folders and rules are their own pages; everything else runs in the page."""
    from django.middleware.csrf import get_token

    from . import mail_delivery, mail_fields, mail_layouts
    from .mail_html import DESIGN, FONTS
    context = workspace_context(request)
    actor = context and context["workspace"]
    if not mail_delivery.allowed(actor):
        raise PermissionDenied
    context = {**context, "operations_page": True, "active_nav": "Mail"}
    tool = request.GET.get("tool")
    if tool in TOOLS:
        return tool_page(request, context, tool)
    if request.method == "POST":
        return HttpResponse("Use the mail workspace.", status=405)
    selected = request.GET.get("item")
    mail = get_object_or_404(SharedMail.objects.defer("html"), pk=selected) if selected and selected.isdecimal() else None
    if mail and request.GET.get("download") and mail.filename:
        return FileResponse(BytesIO(mail.attachment), as_attachment=True, filename=mail.filename, content_type="application/octet-stream")
    if mail and request.GET.get("file"):
        return incoming_file(mail, request.GET["file"])
    custom = list(MailFolder.objects.order_by("name"))
    now = timezone.localtime()
    config = {
        "address": ADDRESS, "me": actor.identity.email, "name": request.user.get_full_name() or actor.identity.email, "csrf": get_token(request),
        "folders": list(folder_links(custom, "")), "custom": [{"key": f"f{f.pk}", "name": f.name} for f in custom],
        "fields": mail_fields.catalogue(), "blocks": mail_layouts.blocks(), "fonts": list(FONTS), "design": DESIGN,
        "contacts": [{"name": c.name, "email": c.email} for c in MailContact.objects.order_by("name")[:500]],
        "zone": now.strftime("%Z"), "offset": int(now.utcoffset().total_seconds() // 60) if now.utcoffset() else 0,
        "sending": bool(settings.RESEND_API_KEY), "notes": NOTES,
        "logo": f"{settings.PUBLIC_BASE_URL.rstrip('/')}{static('images/diginorth-logo.png')}",
        "origin": settings.PUBLIC_BASE_URL.rstrip("/"),
    }
    return render(request, "operations/mailroom.html", {**context, "heading": "DigiNorth Mail", "intro": ADDRESS, "config": config})


def fetch_received(key):
    """One email that reached the shared address, as the mail service keeps it: words, design, headers and files."""
    token=os.environ.get("DIGINORTH_RECEIVING_API_KEY") or settings.RESEND_API_KEY
    response=requests.get(f"https://api.resend.com/emails/receiving/{key}",
        headers={"Authorization":"Bearer "+token},timeout=10)
    response.raise_for_status()
    email=response.json()
    if email["id"]!=str(key) or ADDRESS not in {a.lower() for _,a in getaddresses(email.get("to") or [])}:
        raise ValueError("Recipient mismatch")
    return email


def incoming_design(email):
    """The sender's design, made safe the same way as everything written in Compose, and marked as theirs, not ours."""
    from .mail_html import clean
    html = clean(email.get("html") or "")
    if not re.search(r"<(?:table|img|div|p|a|span|font|h[1-4]|ul|ol|blockquote|center)\b", html):
        return {}
    return {"html": html, "compose": {"incoming": True}}


def receive(data):
    addresses = {addr.lower() for _,addr in getaddresses(data.get("to") or [])}
    if ADDRESS not in addresses:
        return
    key = UUID(data["email_id"])
    if SharedMail.objects.filter(key=key).exists():
        return
    email = fetch_received(key)
    headers={k.lower():v for k,v in (email.get("headers") or {}).items()}
    ref=headers.get("in-reply-to","")
    parent=SharedMail.objects.filter(internet_id=ref).first() if ref else None
    sent_copy = re.fullmatch(r"<([0-9a-f-]{36})@diginorth\.net>", ref.strip()) if ref and not parent else None
    if sent_copy:
        delivery = MailDelivery.objects.filter(key=sent_copy.group(1)).select_related("mail").first()
        parent = delivery.mail if delivery else SharedMail.objects.filter(key=sent_copy.group(1)).first()
    sender=parseaddr(email["from"])[1]
    rule=MailRule.objects.filter(sender__iexact=sender).order_by("pk").first()
    SharedMail.objects.get_or_create(key=key, defaults=dict(folder=f"f{rule.target_id}" if rule else "inbox",
        incoming_files=email.get("attachments") or data.get("attachments") or [], internet_id=(email.get("message_id") or headers.get("message-id",""))[:512],
        thread=(parent.thread or parent.key) if parent else None,provider_id=str(key),
        recipients=email.get("to") or [],cc=email.get("cc") or [],address=parseaddr(email["from"])[1],subject=email.get("subject","")[:255],
        body=email.get("text") or email.get("html") or "", **incoming_design(email)))
