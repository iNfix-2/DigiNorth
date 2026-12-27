"""Sending the emails written in emails.py, once each, and keeping track of what happened to them."""
import time
from datetime import timedelta
from email.utils import parseaddr

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from config.operations.models import ProviderWebhookEvent
from config.people.models import RegistrationApproval

from .models import Email, Unsubscribe


def unreachable(address):
    """Mail to this address bounced or was marked as spam before, so sending again would only hurt delivery for everyone."""
    return (RegistrationApproval.objects.filter(intake__email__iexact=address, delivery__in=["bounced", "complained", "suppressed"]).exists()
            or ProviderWebhookEvent.objects.filter(event_type__in=["email.bounced", "email.complained"], payload__data__to__0__iexact=address).exists()
            or Email.objects.filter(address__iexact=address, status=Email.Status.BOUNCED).exists())


def recently_emailed(workspace, days=3):
    return Email.objects.filter(workspace=workspace, kind__in=[Email.Kind.WEEKLY, Email.Kind.QUIET],
                                created__gte=timezone.now() - timedelta(days=days)).exclude(status=Email.Status.SKIPPED).exists()


def unsubscribed(workspace, kind):
    return Unsubscribe.objects.filter(workspace=workspace, kind=kind).exists()


def queue(kind, key, address, build, *, workspace=None, intake=None, queued_by=None):
    """Write one email down, unless one with this key already exists. build(email_id) returns (subject, html, text) or None."""
    if Email.objects.filter(key=key).exists():
        return None
    try:
        with transaction.atomic():
            row = Email.objects.create(kind=kind, key=key, address=address, workspace=workspace, intake=intake, queued_by=queued_by,
                                       subject="", html="", text="")
            content = build(row.pk)
            if content is None:
                transaction.set_rollback(True)
                return None
            row.subject, row.html, row.text = content
            if unreachable(address):
                row.status, row.error = Email.Status.SKIPPED, "Mail to this address bounced before."
            row.save(update_fields=["subject", "html", "text", "status", "error"])
            return row
    except IntegrityError:
        return None


def send_pending(limit=40, dry_run=False, write=print):
    """Send what is waiting. Each email is claimed first, so two runs at once cannot send it twice."""
    if not dry_run and (not settings.RESEND_API_KEY or not settings.RESEND_FROM_EMAIL):
        write("Email is not set up here, so nothing was sent.")
        return 0
    now = timezone.now()
    Email.objects.filter(status=Email.Status.SENDING, sent__lt=now - timedelta(minutes=15)).update(status=Email.Status.PENDING)
    sent = 0
    for pk in Email.objects.filter(status=Email.Status.PENDING).order_by("pk").values_list("pk", flat=True)[:limit]:
        with transaction.atomic():
            row = Email.objects.select_for_update().filter(pk=pk, status=Email.Status.PENDING).first()
            if row is None:
                continue
            if dry_run:
                write(f"Would send {row.kind} email {row.pk}: {row.subject}")
                continue
            row.status, row.attempts, row.sent = Email.Status.SENDING, row.attempts + 1, now
            row.save(update_fields=["status", "attempts", "sent"])
        try:
            result = transmit(row)
            row.provider_id = (getattr(result, "id", "") or (result.get("id", "") if isinstance(result, dict) else "")) or ""
            row.status, row.error = Email.Status.ACCEPTED, ""
            sent += 1
            from .sent import keep
            keep(f"engage:{row.pk}", row.address, row.subject, row.html, row.text, provider_id=row.provider_id, kind=row.kind,
                 identity=row.workspace.identity if row.workspace_id else None, by=row.queued_by)
        except Exception as error:
            row.status = Email.Status.FAILED if row.attempts >= 3 else Email.Status.PENDING
            row.error = f"The mail service did not take it ({type(error).__name__})."
        row.save(update_fields=["status", "provider_id", "error"])
        time.sleep(float(getattr(settings, "MAIL_SEND_INTERVAL", 0.55)))
    return sent


def transmit(row):
    import resend
    resend.api_key = settings.RESEND_API_KEY
    params = {"from": f"DigiNorth <{parseaddr(settings.RESEND_FROM_EMAIL)[1]}>", "to": [row.address],
              "subject": row.subject, "html": row.html, "text": row.text}
    if getattr(settings, "RESEND_REPLY_TO", ""):
        params["reply_to"] = settings.RESEND_REPLY_TO
    # A one-click stop link that mail apps show beside the sender. Large mail services expect it on regular emails.
    stop = ""
    if row.workspace_id and row.kind in (Email.Kind.WEEKLY, Email.Kind.QUIET, Email.Kind.REPLIES, Email.Kind.NEWS):
        from .emails import stop_link
        stop = stop_link(row.workspace_id, row.kind)
    elif row.intake_id and row.kind == Email.Kind.NEWS:
        from .news import intake_stop_link
        stop = intake_stop_link(row.intake)
    if stop:
        params["headers"] = {"List-Unsubscribe": f"<{stop}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}
    return resend.Emails.send(params, {"idempotency_key": f"engage-{row.key}"})


def webhook(event_type, provider_id):
    """Called for every delivery report from the mail service. Repeated reports change nothing."""
    status = {"email.delivered": Email.Status.DELIVERED, "email.bounced": Email.Status.BOUNCED,
              "email.complained": Email.Status.BOUNCED, "email.failed": Email.Status.FAILED}.get(event_type)
    if status and provider_id:
        rows = Email.objects.filter(provider_id=provider_id)
        if status == Email.Status.DELIVERED:
            rows = rows.filter(Q(status=Email.Status.ACCEPTED) | Q(status=Email.Status.SENDING))
        rows.update(status=status)
