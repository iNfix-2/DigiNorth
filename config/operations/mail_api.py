"""The mail workspace's requests: everything the page asks for without reloading.

Every request checks again that the person may use the shared mailbox. Answers are JSON. Problems come back as
{"error": "..."} in words the sender can act on, never as provider or database details.
"""
import json
import mimetypes
import os
import re
from datetime import datetime
from functools import wraps
from uuid import UUID, uuid4

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.db.models.functions import Substr
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from config.dashboard.layout import workspace_context

from . import mail_audience as A
from . import mail_delivery as D
from . import mail_fields as F
from . import mail_layouts as L
from .mail_html import clean, design_of, outgoing
from .mail_pdf import render as render_pdf
from .models import MailContact, MailDelivery, MailFile, MailFilePart, MailFolder, MailSnippet, MailTemplate, SharedMail
from .shared_mail import ADDRESS, FOLDERS, body_text, folder_links, known_names, others_on

PART = 512 * 1024
FILE_LIMIT = 10 * 1024 * 1024
IMAGE_LIMIT = 5 * 1024 * 1024
IMAGE_TYPES = {"image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif", "image/webp": ".webp"}
BLOCKED_TYPES = (".exe", ".bat", ".cmd", ".com", ".js", ".msi", ".scr", ".vbs", ".jar", ".ps1", ".sh", ".dll")


def mail_actor(request):
    context = workspace_context(request)
    actor = context and context["workspace"]
    if not D.allowed(actor):
        raise PermissionDenied
    return actor


def api(view):
    """JSON in and out, for signed-in mailbox users only."""
    @wraps(view)
    @never_cache
    @login_required
    def wrapper(request, *args, **kwargs):
        try:
            actor = mail_actor(request)
        except PermissionDenied:
            return JsonResponse({"error": "You do not have access to the shared mailbox."}, status=403)
        data = {}
        if request.method == "POST" and request.content_type == "application/json":
            try:
                data = json.loads(request.body or b"{}")
            except json.JSONDecodeError:
                return JsonResponse({"error": "The request could not be read."}, status=400)
            if not isinstance(data, dict):
                return JsonResponse({"error": "The request could not be read."}, status=400)
        try:
            return view(request, actor, data, *args, **kwargs)
        except Http404:
            return JsonResponse({"error": "This message or file no longer exists."}, status=404)
        except PermissionDenied:
            return JsonResponse({"error": "You cannot do that."}, status=403)
    return wrapper


def stamp(value):
    return value.isoformat() if value else ""


def label_of(mail):
    summary = (mail.compose or {}).get("summary") or {}
    if mail.author_id and summary.get("label"):
        return summary["label"] + (f" · {summary['total']}" if summary.get("total", 0) > 1 else "")
    return ""


# Folders and lists
@api
@require_GET
def folders(request, actor, data):
    custom = list(MailFolder.objects.order_by("name"))
    if D.work_waiting():
        D.kick()
    return JsonResponse({"folders": list(folder_links(custom, request.GET.get("folder", ""))), "address": ADDRESS})


@api
@require_GET
def listing(request, actor, data):
    custom = {f"f{f.pk}": f.name for f in MailFolder.objects.all()}
    folder = request.GET.get("folder", "inbox")
    if folder not in FOLDERS and folder not in custom:
        folder = "inbox"
    items = SharedMail.objects.defer("attachment", "body", "html").annotate(start=Substr("body", 1, 400))
    items = items.filter(flagged=True).exclude(folder="trash") if folder == "flagged" else items.filter(folder=folder)
    q = request.GET.get("q", "").strip()[:200]
    if q:
        items = items.filter(Q(subject__icontains=q) | Q(address__icontains=q) | Q(body__icontains=q))
    page = Paginator(items.order_by("-created", "-pk"), 40).get_page(request.GET.get("page"))
    names = known_names([mail.address for mail in page])
    rows = []
    for mail in page:
        person = names.get(mail.address.lower()) or mail.address
        who = label_of(mail) or person
        rows.append({
            "id": mail.pk, "who": (f"To {who}" if who else "No recipient yet") if mail.author_id else who, "subject": F.fill_text(mail.subject, F.LABELS) or "",
            "snippet": " ".join(body_text(mail.start).split())[:140], "unread": mail.unread, "flagged": mail.flagged,
            "files": bool(mail.filename or mail.incoming_files), "folder": mail.folder,
            "when": stamp(mail.scheduled if mail.folder == "scheduled" and mail.scheduled else mail.created), "draft": mail.folder == "drafts",
        })
    return JsonResponse({"folder": folder, "label": custom.get(folder) or FOLDERS[folder][0], "rows": rows, "page": page.number,
                         "pages": page.paginator.num_pages, "count": page.paginator.count, "q": q})


def message_data(mail):
    names = known_names([mail.address])
    who = names.get(mail.address.lower()) or mail.address
    files = [{"name": part.get("filename") or "Attachment", "url": f"/dashboard/mail/?item={mail.pk}&file={part.get('id')}"} for part in mail.incoming_files]
    if mail.filename:
        files.append({"name": mail.filename, "url": f"/dashboard/mail/?item={mail.pk}&download=1"})
    files += [{"name": f.filename, "url": f"/dashboard/mail/api/file/{f.key}/", "size": f.size}
              for f in MailFile.objects.filter(mail=mail, inline=False).order_by("pk")]
    result = {
        "id": mail.pk, "key": str(mail.key), "folder": mail.folder, "subject": F.fill_text(mail.subject, F.LABELS), "address": mail.address,
        "who": label_of(mail) or who, "mine": bool(mail.author_id), "created": stamp(mail.created), "scheduled": stamp(mail.scheduled),
        "to": mail.recipients[:20], "more": max(0, len(mail.recipients) - 20), "cc": mail.cc, "bcc": mail.bcc, "others": others_on(mail),
        "flagged": mail.flagged, "unread": mail.unread, "text": body_text(mail.body), "files": files, "individual": mail.individual,
        "designed": bool(mail.html), "fields": [] if incoming(mail) else sorted(F.used(mail.html, mail.subject)),
    }
    if mail.deliveries.exists():
        result["delivery"] = D.report(mail)
    elif mail.folder == "outbox" and mail.author_id:
        result["legacy_outbox"] = True
    return result


@api
@require_GET
def message(request, actor, data, pk):
    mail = get_object_or_404(SharedMail.objects.defer("attachment"), pk=pk)
    if mail.unread and request.GET.get("peek") != "1":
        SharedMail.objects.filter(pk=mail.pk).update(unread=False)
        mail.unread = False
    result = message_data(mail)
    around = mail.thread or mail.key
    thread = SharedMail.objects.filter(Q(thread=around) | Q(key=around)).exclude(pk=mail.pk).exclude(folder="trash").defer("attachment").order_by("created")
    names = known_names([item.address for item in thread])
    result["thread"] = [{"id": item.pk, "who": names.get(item.address.lower()) or item.address, "mine": bool(item.author_id),
                         "created": stamp(item.created), "text": body_text(item.body)} for item in thread]
    return JsonResponse(result)


def incoming(mail):
    """Mail that reached us with the sender's own design: shown as they made it, never as one of our messages."""
    return not mail.author_id and bool((mail.compose or {}).get("incoming"))


# The sender's design is cleaned when it arrives and again here. The frame it shows in runs no scripts,
# and this policy stops it loading anything but pictures and fonts.
INCOMING_POLICY = "default-src 'none'; img-src https: http: data:; style-src 'unsafe-inline'; font-src https: data:"


def incoming_page(html, subject=""):
    from html import escape
    return (f'<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="{INCOMING_POLICY}">'
            f'<meta name="referrer" content="no-referrer"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(subject)}</title>'
            '<style>body{margin:0;padding:18px 20px;font-family:Arial,Helvetica,sans-serif;font-size:15px;line-height:1.5;color:#0b1e3c;background:#fff;word-wrap:break-word}'
            'img{max-width:100%;height:auto} table{max-width:100%} a{color:#0059dd}'
            'blockquote{margin:0 0 12px;padding:4px 0 4px 14px;border-left:3px solid #d8e1ed;color:#475873}</style>'
            f'</head><body>{clean(html)}</body></html>')


@api
@require_GET
def message_html(request, actor, data, pk):
    """The design of a message, for a sandboxed frame: ours as people received it, or the sender's own for incoming mail."""
    mail = get_object_or_404(SharedMail.objects.defer("attachment"), pk=pk)
    if not mail.html:
        raise Http404
    if incoming(mail):
        return JsonResponse({"html": incoming_page(mail.html, mail.subject), "subject": mail.subject})
    values = {name: f"[{label}]" for name, label in F.LABELS.items()}
    subject, html, _ = D.compose_copy(mail, values)
    return JsonResponse({"html": html, "subject": subject})


@api
@require_POST
def act(request, actor, data, pk):
    """Flag, read, archive, bin, restore or move one message."""
    action, target = str(data.get("action", "")), str(data.get("target", ""))
    codes = {f"f{f.pk}": f.name for f in MailFolder.objects.all()}
    with transaction.atomic():
        row = get_object_or_404(SharedMail.objects.select_for_update().defer("attachment"), pk=pk)
        if action == "flag":
            row.flagged = not row.flagged if "value" not in data else bool(data["value"])
            done = "Flagged." if row.flagged else "Flag removed."
        elif action == "read":
            row.unread = not row.unread if "value" not in data else not bool(data["value"])
            done = "Marked as unread." if row.unread else "Marked as read."
        elif action == "move":
            if row.folder in ("outbox", "scheduled", "drafts") or target not in codes:
                return JsonResponse({"error": "This message cannot go to that folder."}, status=400)
            row.folder = target
            done = f"Moved to {codes[target]}."
        elif row.folder in ("outbox", "scheduled"):
            return JsonResponse({"error": "Messages on their way out cannot be moved."}, status=400)
        elif action == "restore":
            row.folder = row.original_folder or ("sent" if row.author_id else "inbox")
            row.original_folder = ""
            done = f"Moved back to {codes.get(row.folder) or FOLDERS.get(row.folder, ('its folder',))[0]}."
        elif action in ("archive", "trash"):
            if row.folder not in ("archive", "trash"):
                row.original_folder = row.folder
            row.folder = action
            done = f"Moved to {FOLDERS[action][0]}."
        else:
            return JsonResponse({"error": "Unknown action."}, status=400)
        row.save(update_fields=["flagged", "unread", "original_folder", "folder"])
    return JsonResponse({"ok": True, "done": done, "folder": row.folder, "flagged": row.flagged, "unread": row.unread})


# Drafts
def draft_data(mail):
    compose = mail.compose or {}
    return {"id": mail.pk, "key": str(mail.key), "folder": mail.folder, "subject": mail.subject, "html": mail.html or "",
            "compose": compose, "version": mail.version, "updated": stamp(mail.updated),
            "files": [{"key": str(f.key), "name": f.filename, "size": f.size, "received": f.received, "type": f.content_type}
                      for f in MailFile.objects.filter(mail=mail, inline=False).order_by("pk")]}


def legacy_html(text):
    from django.utils.html import linebreaks, urlize
    return clean(linebreaks(urlize(text or "")))


@api
@require_GET
def draft(request, actor, data, pk):
    mail = get_object_or_404(SharedMail.objects.defer("attachment"), pk=pk, author__isnull=False)
    if mail.folder != "drafts":
        return JsonResponse({"error": "This message has already gone out.", "folder": mail.folder}, status=409)
    result = draft_data(mail)
    if not mail.html and mail.body:
        result["html"] = legacy_html(mail.body)
    if not mail.compose:
        tokens = lambda values: [f"e:{v.lower()}" for v in values]
        result["compose"] = {"recipients": {"to": tokens(mail.recipients or ([mail.address] if mail.address else [])), "cc": tokens(mail.cc), "bcc": tokens(mail.bcc)}}
    return JsonResponse(result)


@api
@require_GET
def start(request, actor, data):
    """What a new message starts with: empty, a reply, a forward, or a message to one address."""
    mode, pk = request.GET.get("mode", "new"), request.GET.get("of", "")
    result = {"key": str(uuid4()), "subject": "", "html": "", "compose": {"recipients": {"to": [], "cc": [], "bcc": []}}}
    signature = MailSnippet.objects.filter(owner=actor.identity, kind="signature", default=True).first()
    to = request.GET.get("to", "").strip().lower()
    if to and A.valid_address(to):
        result["compose"]["recipients"]["to"] = [f"e:{to}"]
    if mode in ("reply", "replyall", "forward") and pk.isdecimal():
        mail = get_object_or_404(SharedMail.objects.defer("attachment"), pk=pk)
        prefix = "Fwd: " if mode == "forward" else "Re: "
        subject = F.fill_text(mail.subject, F.LABELS)
        result["subject"] = subject if subject.lower().startswith(prefix.strip().lower()) else prefix + subject
        sent = timezone.localtime(mail.created)
        quoted = legacy_html(body_text(mail.body))
        who = mail.address if not mail.author_id else ADDRESS
        result["html"] = (f'<p><br></p><p>On {sent.day} {sent:%B %Y}, {who} wrote:</p>'
                          f'<blockquote style="margin:0 0 12px;padding:4px 0 4px 14px;border-left:3px solid #d8e1ed;color:#475873">{quoted}</blockquote>')
        recipients = result["compose"]["recipients"]
        if mode != "forward" and not mail.author_id:
            recipients["to"] = [f"e:{mail.address.lower()}"]
        elif mode != "forward":
            recipients["to"] = [f"e:{a.lower()}" for a in mail.recipients[:30]]
        if mode == "replyall":
            recipients["cc"] = [f"e:{a.lower()}" for a in others_on(mail)]
        result["compose"]["individual"] = False
        result["compose"]["reply_to"] = mail.pk
        result["compose"]["in_reply_to"] = mail.internet_id or (f"<{mail.key}@diginorth.net>" if mail.author_id else "")
        result["compose"]["thread"] = str(mail.thread or mail.key)
    if signature and mode == "new":
        result["html"] = f'<p><br></p><div class="dn-signature">{signature.html}</div>'
    elif signature:
        result["html"] = f'<p><br></p><div class="dn-signature">{signature.html}</div>' + result["html"]
    return JsonResponse(result)


ALLOWED_COMPOSE = ("recipients", "exclude", "records", "fallbacks", "design", "individual", "document", "template", "reply_to", "in_reply_to", "thread")


def compose_from(data, before):
    compose = {**(before or {})}
    incoming = data.get("compose") if isinstance(data.get("compose"), dict) else {}
    for key in ALLOWED_COMPOSE:
        if key in incoming:
            compose[key] = incoming[key]
    recipients = compose.get("recipients") if isinstance(compose.get("recipients"), dict) else {}
    compose["recipients"] = {name: [str(t)[:400] for t in (recipients.get(name) or []) if isinstance(t, str)][:200] for name in ("to", "cc", "bcc")}
    compose["exclude"] = sorted({str(e).lower()[:320] for e in (compose.get("exclude") or []) if isinstance(e, str)})[:5000]
    compose["records"] = {k: int(v) for k, v in (compose.get("records") or {}).items() if k in F.PICKABLE and str(v).isdecimal()}
    compose["fallbacks"] = {k: str(v)[:300] for k, v in (compose.get("fallbacks") or {}).items() if k in F.FIELDS and str(v).strip()}
    compose["design"] = design_of(compose.get("design"))
    compose["individual"] = bool(compose.get("individual", True))
    document = compose.get("document") if isinstance(compose.get("document"), dict) else {}
    compose["document"] = {k: document[k] for k in ("orientation", "size", "margin", "header", "footer", "numbers", "title") if k in document}
    for key in ("template", "in_reply_to", "thread"):
        compose[key] = str(compose.get(key) or "")[:512]
    return compose


@api
@require_POST
def save(request, actor, data):
    """Save a draft in the background. The first save makes it; later ones update it, unless it has gone out."""
    try:
        key = UUID(str(data.get("key", "")))
    except ValueError:
        return JsonResponse({"error": "The draft could not be saved."}, status=400)
    html = clean(str(data.get("html", ""))[:400_000])
    subject = F.subject_tokens(clean(str(data.get("subject", ""))[:2000]))
    subject = re.sub(r"<[^>]+>", "", subject).replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">").replace("&nbsp;", " ").strip()[:255]
    with transaction.atomic():
        mail, created = SharedMail.objects.select_for_update().get_or_create(key=key, defaults={
            "author": actor.identity, "folder": "drafts", "address": "", "subject": "", "body": "", "unread": False, "workspace": actor})
        if mail.author_id is None:
            raise PermissionDenied
        if mail.folder != "drafts":
            return JsonResponse({"error": "This message has already gone out.", "folder": mail.folder, "id": mail.pk}, status=409)
        version = data.get("version")
        if not created and isinstance(version, int) and version < mail.version:
            return JsonResponse({"error": "This draft was changed in another window. Reopen it to see the latest version.",
                                 "conflict": True, "id": mail.pk, "version": mail.version}, status=409)
        compose = compose_from(data, mail.compose)
        audience = A.Audience(actor, compose["recipients"], compose["exclude"])
        mail.subject, mail.html, mail.compose = subject, html, compose
        mail.body = body_text(outgoing(html))
        mail.address = next(iter(audience.people), "")[:320]
        mail.recipients, mail.cc, mail.bcc = audience.addresses("to")[:200], audience.addresses("cc")[:200], audience.addresses("bcc")[:200]
        mail.compose["summary"] = D.summary(audience)
        # Names for the chips, so a reopened draft shows them before the count comes back.
        mail.compose["labels"] = {g["token"]: {"label": g["label"], "detail": g["detail"], "count": g["count"], "kind": g["kind"]}
                                  for g in audience.groups[:200] if g.get("kind") != "address"}
        mail.version += 1
        mail.workspace = actor
        mail.save()
    return JsonResponse({"id": mail.pk, "version": mail.version, "saved": stamp(mail.updated), "total": audience.total()})


@api
@require_POST
def discard(request, actor, data, pk):
    with transaction.atomic():
        mail = get_object_or_404(SharedMail.objects.select_for_update(), pk=pk, folder="drafts")
        mail.original_folder, mail.folder = "drafts", "trash"
        mail.save(update_fields=["original_folder", "folder"])
    return JsonResponse({"ok": True, "done": "Draft moved to Trash."})


# People, groups and records
@api
@require_GET
def people(request, actor, data):
    return JsonResponse(A.search(actor, request.GET.get("q", "")))


@api
@require_GET
def groups(request, actor, data):
    return JsonResponse({"rows": A.browse(actor, request.GET.get("parent", "")[:100])})


@api
@require_POST
def audience(request, actor, data):
    """The unique total for To, Cc and Bcc as they stand, or the people in one group."""
    recipients = data.get("recipients") if isinstance(data.get("recipients"), dict) else {}
    exclude = [str(e) for e in (data.get("exclude") or []) if isinstance(e, str)]
    if data.get("expand"):
        return JsonResponse(A.members_of(actor, str(data["expand"])[:400], exclude))
    result = A.Audience(actor, {k: [str(t) for t in (recipients.get(k) or []) if isinstance(t, str)] for k in ("to", "cc", "bcc")}, exclude)
    return JsonResponse(result.summary(limit=int(data.get("people") or 0) and 500))


@api
@require_GET
def records(request, actor, data):
    category = request.GET.get("category", "")
    if category == "any":
        q = request.GET.get("q", "")
        found = []
        for name in F.PICKABLE:
            found += [{**row, "category": name} for row in F.find_records(actor, name, q)[:4]]
        return JsonResponse({"rows": found})
    if category not in F.PICKABLE:
        return JsonResponse({"rows": []})
    pk = request.GET.get("id", "")
    return JsonResponse({"rows": F.find_records(actor, category, request.GET.get("q", ""), int(pk) if pk.isdecimal() else None)})


# Review and sending
def draft_for(pk):
    return get_object_or_404(SharedMail.objects.defer("attachment"), pk=pk, folder="drafts", author__isnull=False)


@api
@require_POST
def review(request, actor, data, pk):
    return JsonResponse(D.plan(draft_for(pk), actor).report())


@api
@require_POST
def preview(request, actor, data, pk):
    mail = get_object_or_404(SharedMail.objects.defer("attachment"), pk=pk)
    if mail.folder != "drafts":
        values = {name: f"[{label}]" for name, label in F.LABELS.items()}
        subject, html, text = D.compose_copy(mail, values)
        return JsonResponse({"subject": subject, "html": html, "text": text, "to": mail.recipients[:5], "from": D.SENDER, "index": 1, "of": 1, "people": []})
    return JsonResponse(D.preview(mail, actor, str(data.get("email", ""))[:320]))


def when_from(data):
    value = str(data.get("when") or "")
    if not value:
        return None
    moment = parse_datetime(value)
    if moment and timezone.is_naive(moment):
        moment = timezone.make_aware(moment)
    return moment


@api
@require_POST
def send(request, actor, data, pk):
    when = when_from(data)
    if data.get("when") and (not when or when <= timezone.now()):
        return JsonResponse({"error": "Choose a time in the future."}, status=400)
    if when and (when - timezone.now()).days > 365:
        return JsonResponse({"error": "Choose a time within the next year."}, status=400)
    if not settings.RESEND_API_KEY and not getattr(settings, "MAIL_QUEUE_INLINE", False):
        return JsonResponse({"error": "Mail sending is not set up on this server, so nothing was sent. Your draft is safe."}, status=503)
    try:
        mail, queued = D.queue(pk, actor, str(data.get("fingerprint", "")), when, bool(data.get("confirmed")))
    except SharedMail.DoesNotExist:
        raise Http404
    except D.Changed as changed:
        return JsonResponse({"error": "The recipients or the message changed since your review. Check the review again.", "review": changed.result.report()}, status=409)
    except D.Blocked as blocked:
        return JsonResponse({"error": "Some things need your attention before sending.", "review": blocked.result.report()}, status=400)
    except D.NeedsConfirmation as asked:
        return JsonResponse({"error": "Confirm that you mean to send this to everyone.", "review": asked.result.report()}, status=400)
    if not queued:
        return JsonResponse({"id": mail.pk, "folder": mail.folder, "done": "This message was already sent.", "repeat": True})
    total = mail.deliveries.count()
    words = "email" if total == 1 else "emails"
    done = (f"Scheduled {total} {words}." if when else f"Sending {total} {words}.") if mail.individual else ("Scheduled." if when else "Sending.")
    return JsonResponse({"id": mail.pk, "folder": mail.folder, "done": done})


@api
@require_POST
def send_test(request, actor, data, pk):
    mail = draft_for(pk)
    if not settings.RESEND_API_KEY:
        return JsonResponse({"error": "Mail sending is not set up on this server, so no test was sent."}, status=503)
    tests = int((mail.compose or {}).get("tests", 0))
    if tests >= 25:
        return JsonResponse({"error": "You have sent 25 tests of this message. Send it, or start a new one."}, status=429)
    try:
        address = D.send_test(mail, actor, str(data.get("email", ""))[:320])
    except Exception:
        return JsonResponse({"error": "The test could not be sent. Try again in a minute."}, status=502)
    SharedMail.objects.filter(pk=mail.pk).update(compose={**(mail.compose or {}), "tests": tests + 1})
    return JsonResponse({"done": f"Test sent to {address}."})


@api
@require_POST
def retry(request, actor, data, pk):
    mail = get_object_or_404(SharedMail.objects.defer("attachment"), pk=pk)
    if not mail.deliveries.exists():
        return legacy_retry(mail)
    count = D.retry(mail)
    return JsonResponse({"done": f"Trying {count} email{'' if count == 1 else 's'} again." if count else "Nothing failed, so nothing was sent again.",
                         "folder": SharedMail.objects.get(pk=mail.pk).folder})


def legacy_retry(mail):
    """Messages written before the workspace kept one record per email: send again with their original request key."""
    if mail.folder != "outbox" or not mail.author_id:
        return JsonResponse({"error": "Nothing to try again."}, status=400)
    import base64
    import resend
    resend.api_key = settings.RESEND_API_KEY
    payload = {"from": D.SENDER, "reply_to": ADDRESS, "to": mail.recipients or [mail.address], "subject": mail.subject, "text": mail.body,
               "headers": {"Message-ID": f"<{mail.key}@diginorth.net>"}}
    for name in ("cc", "bcc"):
        if getattr(mail, name):
            payload[name] = getattr(mail, name)
    if mail.filename:
        payload["attachments"] = [{"filename": mail.filename, "content": base64.b64encode(bytes(mail.attachment)).decode()}]
    try:
        receipt = resend.Emails.send(payload, {"idempotency_key": str(mail.key)})
    except Exception:
        return JsonResponse({"error": "We still could not confirm that this was sent. It stays in your Outbox."}, status=502)
    SharedMail.objects.filter(pk=mail.pk, folder="outbox").update(folder="sent", provider_id=receipt["id"], internet_id=payload["headers"]["Message-ID"])
    return JsonResponse({"done": "Message sent.", "folder": "sent"})


@api
@require_POST
def cancel(request, actor, data, pk):
    mail = get_object_or_404(SharedMail.objects.defer("attachment"), pk=pk)
    if not D.cancel_schedule(mail):
        return JsonResponse({"error": "This message can no longer be stopped."}, status=400)
    return JsonResponse({"done": "Moved back to Drafts. Nothing was sent.", "folder": "drafts"})


@api
@require_GET
def deliveries(request, actor, data, pk):
    mail = get_object_or_404(SharedMail.objects.defer("attachment"), pk=pk)
    try:
        page = int(request.GET.get("page", 1))
    except ValueError:
        page = 1
    return JsonResponse({**D.report(mail, page), "folder": mail.folder})


# Files
def safe_name(name):
    name = os.path.basename(str(name or "file")).strip().replace("\x00", "")
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", name)[:180]
    return name or "file"


@api
@require_POST
def upload(request, actor, data):
    """One piece of a file. Pieces are small enough for any server in front of DigiNorth."""
    post = request.POST
    chunk = request.FILES.get("chunk")
    inline = post.get("inline") == "1"
    try:
        size, index = int(post.get("size", 0)), int(post.get("index", 0))
    except ValueError:
        return JsonResponse({"error": "The file could not be read."}, status=400)
    limit = IMAGE_LIMIT if inline else FILE_LIMIT
    if not chunk or size <= 0 or chunk.size > PART:
        return JsonResponse({"error": "The file could not be read."}, status=400)
    if size > limit:
        return JsonResponse({"error": f"Choose a file under {limit // (1024 * 1024)} MB."}, status=400)
    name = safe_name(post.get("name"))
    if name.lower().endswith(BLOCKED_TYPES):
        return JsonResponse({"error": "Mail services refuse this kind of file. Put it in a zip file or share a link."}, status=400)
    with transaction.atomic():
        if index == 0:
            mail = None
            if not inline:
                try:
                    key = UUID(post.get("mail", ""))
                except ValueError:
                    return JsonResponse({"error": "Save the draft first."}, status=400)
                mail, _ = SharedMail.objects.get_or_create(key=key, defaults={"author": actor.identity, "folder": "drafts", "address": "", "subject": "",
                                                                             "body": "", "unread": False, "workspace": actor})
                if mail.folder != "drafts" or mail.author_id is None:
                    return JsonResponse({"error": "This message has already gone out."}, status=409)
                current = sum(MailFile.objects.filter(mail=mail, inline=False).values_list("size", flat=True))
                if current + size > D.ATTACHMENT_LIMIT:
                    return JsonResponse({"error": "Attachments can add up to 20 MB. Remove one or share a link instead."}, status=400)
            kind = post.get("type") or mimetypes.guess_type(name)[0] or "application/octet-stream"
            if inline and kind not in IMAGE_TYPES:
                return JsonResponse({"error": "Choose a PNG, JPEG, GIF or WebP picture."}, status=400)
            item = MailFile.objects.create(owner=actor.identity, mail=mail, filename=name, content_type=kind[:100], size=size, inline=inline)
        else:
            try:
                part_of = UUID(post.get("file", ""))
            except ValueError:
                return JsonResponse({"error": "The upload was interrupted. Try adding the file again."}, status=400)
            item = get_object_or_404(MailFile.objects.select_for_update(), key=part_of, owner=actor.identity)
            if MailFilePart.objects.filter(file=item, index=index).exists():
                return JsonResponse(file_data(item))
        if item.received + chunk.size > item.size or index != item.parts.count():
            return JsonResponse({"error": "The upload was interrupted. Try adding the file again."}, status=400)
        MailFilePart.objects.create(file=item, index=index, data=chunk.read())
        item.received += chunk.size
        item.save(update_fields=["received"])
    if item.complete and inline:
        from io import BytesIO

        from PIL import Image
        try:
            with Image.open(BytesIO(item.read())) as picture:
                picture.verify()
        except Exception:
            item.delete()
            return JsonResponse({"error": "That picture could not be opened. Try another file."}, status=400)
    return JsonResponse(file_data(item))


def file_data(item):
    result = {"key": str(item.key), "name": item.filename, "size": item.size, "received": item.received, "complete": item.complete, "type": item.content_type}
    if item.inline:
        result["url"] = f"/mail/image/{item.key}/{item.filename}"
    return result


@api
@require_POST
def remove_file(request, actor, data, key):
    item = get_object_or_404(MailFile, key=key, inline=False)
    if item.mail and item.mail.folder != "drafts":
        return JsonResponse({"error": "This message has already gone out."}, status=409)
    item.delete()
    return JsonResponse({"ok": True})


@never_cache
@login_required
def download(request, key):
    mail_actor(request)
    item = get_object_or_404(MailFile, key=key)
    if not item.complete:
        raise Http404
    from io import BytesIO
    return FileResponse(BytesIO(item.read()), as_attachment=True, filename=item.filename, content_type="application/octet-stream")


def image(request, key, name=""):
    """Pictures inside messages. Public, as every mail app must fetch them, but only by their unguessable link."""
    item = get_object_or_404(MailFile, key=key, inline=True)
    if not item.complete or item.content_type not in IMAGE_TYPES:
        raise Http404
    response = HttpResponse(item.read(), content_type=item.content_type)
    response["Cache-Control"] = "public, max-age=31536000, immutable"
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Security-Policy"] = "default-src 'none'"
    return response


def inline_image(src):
    match = re.search(r"/mail/image/([0-9a-f-]{36})/", src or "")
    if not match:
        return None
    item = MailFile.objects.filter(key=match.group(1), inline=True).first()
    return item.read() if item and item.complete else None


@api
@require_POST
def pdf(request, actor, data):
    """The document view as a PDF: downloaded, or attached to the draft."""
    html = clean(str(data.get("html", ""))[:400_000])
    options = data.get("options") if isinstance(data.get("options"), dict) else {}
    content = render_pdf(html, options, inline_image)
    name = safe_name((str(options.get("filename") or options.get("title") or "document")).strip()[:80] or "document")
    if not name.lower().endswith(".pdf"):
        name += ".pdf"
    if data.get("attach"):
        try:
            key = UUID(str(data.get("mail", "")))
        except ValueError:
            return JsonResponse({"error": "Save the draft first."}, status=400)
        with transaction.atomic():
            mail, _ = SharedMail.objects.get_or_create(key=key, defaults={"author": actor.identity, "folder": "drafts", "address": "", "subject": "",
                                                                         "body": "", "unread": False, "workspace": actor})
            if mail.folder != "drafts":
                return JsonResponse({"error": "This message has already gone out."}, status=409)
            if sum(MailFile.objects.filter(mail=mail, inline=False).values_list("size", flat=True)) + len(content) > D.ATTACHMENT_LIMIT:
                return JsonResponse({"error": "Attachments can add up to 20 MB."}, status=400)
            item = MailFile.objects.create(owner=actor.identity, mail=mail, filename=name, content_type="application/pdf", size=len(content), received=len(content))
            for index, start_at in enumerate(range(0, len(content), PART)):
                MailFilePart.objects.create(file=item, index=index, data=content[start_at:start_at + PART])
        return JsonResponse(file_data(item))
    response = HttpResponse(content, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    return response


# Templates and blocks
def template_data(item, actor):
    return {"id": f"saved:{item.pk}", "name": item.name, "purpose": item.description, "category": item.category or ("Shared" if item.shared else "Mine"),
            "subject": item.subject, "html": item.html, "design": item.design, "shared": item.shared, "mine": item.owner_id == actor.identity_id,
            "owner": item.owner.user.get_full_name() or item.owner.email, "updated": stamp(item.updated)}


def visible_templates(actor):
    return MailTemplate.objects.filter(Q(owner=actor.identity) | Q(shared=True)).select_related("owner__user")


@api
def templates(request, actor, data):
    if request.method == "GET":
        saved = [template_data(t, actor) for t in visible_templates(actor).order_by("-updated")]
        return JsonResponse({"builtin": L.templates(), "saved": saved})
    name = str(data.get("name", "")).strip()[:120]
    if not name:
        return JsonResponse({"error": "Give the template a name."}, status=400)
    html = clean(str(data.get("html", ""))[:400_000])
    subject = F.subject_tokens(str(data.get("subject", "")))[:255]
    item = MailTemplate.objects.create(owner=actor.identity, shared=bool(data.get("shared")), name=name, description=str(data.get("description", ""))[:250],
                                       category=str(data.get("category", ""))[:40], subject=subject, html=html, design=design_of(data.get("design")))
    return JsonResponse({"template": template_data(item, actor), "done": f"Saved “{name}”" + (" for the whole team." if item.shared else " for you.")})


@api
@require_POST
def template_act(request, actor, data, pk):
    item = get_object_or_404(visible_templates(actor), pk=pk)
    action = data.get("action")
    if action == "duplicate":
        copy = MailTemplate.objects.create(owner=actor.identity, shared=False, name=f"{item.name} (copy)"[:120], description=item.description,
                                           category=item.category, subject=item.subject, html=item.html, design=item.design)
        return JsonResponse({"template": template_data(copy, actor), "done": "Copied. The copy is yours to change."})
    if item.owner_id != actor.identity_id:
        return JsonResponse({"error": "Only the person who saved this template can change it. Make a copy instead."}, status=403)
    if action == "delete":
        item.delete()
        return JsonResponse({"ok": True, "done": "Template deleted."})
    if action == "update":
        for key, limit in (("name", 120), ("description", 250), ("category", 40)):
            if key in data:
                setattr(item, key, str(data[key]).strip()[:limit] or getattr(item, key))
        if "shared" in data:
            item.shared = bool(data["shared"])
        if "html" in data:
            item.html = clean(str(data["html"])[:400_000])
            item.subject = F.subject_tokens(str(data.get("subject", item.subject)))[:255]
            item.design = design_of(data.get("design", item.design))
        item.save()
        return JsonResponse({"template": template_data(item, actor), "done": "Template saved."})
    return JsonResponse({"error": "Unknown action."}, status=400)


def snippet_data(item, actor):
    return {"id": item.pk, "kind": item.kind, "name": item.name, "html": item.html, "shared": item.shared, "default": item.default,
            "mine": item.owner_id == actor.identity_id}


@api
def snippets(request, actor, data):
    visible = MailSnippet.objects.filter(Q(owner=actor.identity) | Q(shared=True)).order_by("kind", "name")
    if request.method == "GET":
        return JsonResponse({"rows": [snippet_data(s, actor) for s in visible], "blocks": L.blocks()})
    kind = data.get("kind") if data.get("kind") in MailSnippet.Kind.values else "block"
    name = str(data.get("name", "")).strip()[:120]
    html = clean(str(data.get("html", ""))[:100_000])
    if not name or not html.strip():
        return JsonResponse({"error": "Give it a name and some content."}, status=400)
    with transaction.atomic():
        default = bool(data.get("default")) and kind == "signature"
        if default:
            MailSnippet.objects.filter(owner=actor.identity, kind="signature").update(default=False)
        item = MailSnippet.objects.create(owner=actor.identity, kind=kind, name=name, html=html, shared=bool(data.get("shared")), default=default)
    return JsonResponse({"row": snippet_data(item, actor), "done": "Signature saved." if kind == "signature" else "Block saved."})


@api
@require_POST
def snippet_act(request, actor, data, pk):
    item = get_object_or_404(MailSnippet, pk=pk, owner=actor.identity)
    if data.get("action") == "delete":
        item.delete()
        return JsonResponse({"ok": True, "done": "Removed."})
    if data.get("action") == "default" and item.kind == "signature":
        with transaction.atomic():
            MailSnippet.objects.filter(owner=actor.identity, kind="signature").update(default=False)
            item.default = True
            item.save(update_fields=["default"])
        return JsonResponse({"row": snippet_data(item, actor), "done": "New messages will start with this signature."})
    return JsonResponse({"error": "Unknown action."}, status=400)


@api
@require_GET
def poll(request, actor, data):
    """Every half minute: folder counts, the newest message, and a nudge to anything waiting to be sent."""
    if D.work_waiting():
        D.kick()
    custom = list(MailFolder.objects.order_by("name"))
    newest = SharedMail.objects.filter(folder="inbox").order_by("-pk").values_list("pk", flat=True).first() or 0
    return JsonResponse({"folders": list(folder_links(custom, "")), "newest": newest, "now": stamp(timezone.now())})


def contacts_json():
    return [{"name": c.name, "email": c.email} for c in MailContact.objects.order_by("name")[:500]]
