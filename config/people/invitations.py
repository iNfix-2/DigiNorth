import hashlib
import re
import secrets
from datetime import timedelta
from email.utils import parseaddr
from uuid import uuid4

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone

from config.invitation_url import public_origin

from .models import Appointment, Invitation

SUBJECT = "You're Invited to Join the DigiNorth Ecosystem"


def invitation_content(invitation):
    if invitation.role == "ambassador":
        return "DigiNorth Ambassador appointment", "emails/ambassador_invitation.html", "emails/ambassador_invitation.txt"
    if invitation.role == "management":
        return "DigiNorth Management appointment", "emails/management_invitation.html", "emails/management_invitation.txt"
    return SUBJECT, "emails/member_invitation.html", "emails/member_invitation.txt"


def new_token():
    raw = secrets.token_urlsafe(32)
    return raw, hashlib.sha256(raw.encode()).hexdigest()


def token_matches(invitation, raw):
    return bool(invitation.token_hash) and secrets.compare_digest(
        invitation.token_hash, hashlib.sha256(raw.encode()).hexdigest())


def accept_url(token):
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        raise ValueError("A generated invitation token is required.")
    origin = public_origin(settings.PUBLIC_BASE_URL, debug=settings.DEBUG)
    return origin + reverse("invitations:accept", kwargs={"token": token})


def send_invitation(invitation, raw_token):
    link = accept_url(raw_token)
    context = {"invitation": invitation, "accept_url": link, "expiry_hours": settings.INVITATION_EXPIRY_HOURS,
               "logo_url": f"{settings.PUBLIC_BASE_URL}/static/images/diginorth-logo.png"}
    subject, html_template, text_template = invitation_content(invitation)
    text = render_to_string(text_template, context)
    html = render_to_string(html_template, context)
    return deliver_email(invitation.email, subject, html, text, idempotency_key=invitation.idempotency_key)


def appointment_review_url(token):
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        raise ValueError("A generated appointment token is required.")
    origin = public_origin(settings.PUBLIC_BASE_URL, debug=settings.DEBUG)
    return origin + reverse("invitations:appointment_review", kwargs={"token": token})


def prepare_appointment_send(appointment):
    raw, digest = new_token()
    appointment.token_hash = digest
    appointment.expires_at = timezone.now() + timedelta(hours=settings.INVITATION_EXPIRY_HOURS)
    return raw


def send_appointment_email(appointment, raw_token):
    """Use the proven Resend client without changing the Member workflow."""
    link = appointment_review_url(raw_token)
    context = {
        "appointment": appointment,
        "member": appointment.assignment.identity.user,
        "review_url": link,
        "expiry_hours": settings.INVITATION_EXPIRY_HOURS,
        "logo_url": f"{settings.PUBLIC_BASE_URL}/static/images/diginorth-logo.png",
    }
    subject = f"DigiNorth {appointment.assignment.get_role_display()} appointment"
    return deliver_email(appointment.assignment.identity.email, subject,
                         render_to_string("emails/appointment.html", context),
                         render_to_string("emails/appointment.txt", context),
                         idempotency_key=f"appointment-{appointment.pk}-{appointment.delivery_attempts}")


def deliver_email(to, subject, html, text, *, idempotency_key):
    """Send an email via Resend; only configured DigiNorth sender details are used."""
    if not settings.RESEND_API_KEY:
        raise ImproperlyConfigured("Resend is not configured. Set RESEND_API_KEY in the private .env file.")
    if not settings.RESEND_DOMAIN or not settings.RESEND_FROM_EMAIL:
        raise ImproperlyConfigured("Configure RESEND_DOMAIN and RESEND_FROM_EMAIL before sending.")
    sender_address = parseaddr(settings.RESEND_FROM_EMAIL)[1]
    if "@" not in sender_address:
        raise ImproperlyConfigured("RESEND_FROM_EMAIL must be a valid email address.")
    from_domain = sender_address.rsplit('@', 1)[-1].lower()
    if from_domain != settings.RESEND_DOMAIN and not from_domain.endswith('.' + settings.RESEND_DOMAIN):
        raise ImproperlyConfigured("RESEND_FROM_EMAIL must use the verified RESEND_DOMAIN.")
    import resend
    resend.api_key = settings.RESEND_API_KEY
    sender = f"DigiNorth Management <{sender_address}>"
    params = {"from": sender, "to": [to], "subject": subject, "html": html, "text": text}
    if settings.RESEND_REPLY_TO:
        params["reply_to"] = settings.RESEND_REPLY_TO
    result = resend.Emails.send(params, {"idempotency_key": idempotency_key})
    from config.engage.sent import keep
    keep(f"platform:{idempotency_key}", to, subject, html, text, provider_id=provider_message_id(result), kind="platform")
    return result


def sanitise_mail_error(error):
    """Persist provider diagnostics without retaining recipients, tokens, or credentials."""
    code = str(getattr(error, "code", "")).strip()
    error_type = re.sub(r"[^a-z0-9_-]", "", str(getattr(error, "error_type", "")).lower())[:48]
    if code.isdigit() and error_type:
        return f"Resend rejected transmission (HTTP {code}: {error_type}). Check provider configuration and logs in Resend."
    name = type(error).__name__
    return f"Resend transmission error ({name}). Check provider configuration and logs in Resend."


def transmission_is_uncertain(error):
    labels = (type(error).__name__ + " " + str(getattr(error, "error_type", ""))).lower()
    return any(part in labels for part in ("timeout", "connection", "network", "httpclienterror"))


def provider_message_id(result):
    """Return Resend's message identifier, or an empty value for an unverifiable response."""
    value = getattr(result, "id", "") or (result.get("id", "") if isinstance(result, dict) else "")
    return value if isinstance(value, str) and value else ""


def prepare_send(invitation):
    raw, hashed = new_token()
    invitation.token_hash = hashed
    invitation.status = Invitation.Status.OUTSTANDING
    invitation.email_status = Invitation.EmailStatus.PENDING
    invitation.email_provider = "resend"
    invitation.provider_email_id = ""
    invitation.idempotency_key = f"diginorth-invitation-{invitation.reference}-{uuid4()}"
    invitation.expires_at = timezone.now() + timedelta(hours=settings.INVITATION_EXPIRY_HOURS)
    invitation.delivery_error = ""
    invitation.save(update_fields=("token_hash", "status", "email_status", "expires_at", "delivery_error", "email_provider", "provider_email_id", "idempotency_key"))
    return raw
