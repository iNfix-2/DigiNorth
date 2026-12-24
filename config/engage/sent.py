"""A copy of every email DigiNorth sends by itself, in the Sent folder of DigiNorth Mail.

Each copy is one message "To" the person, with the design, the words and a delivery report that the mail service's
reports keep up to date. Private links are taken out of the copy (account set-up, invitations, the stop link and links
that count clicks), so reading Sent can never set up someone's account, accept their invitation or count as their click.
Keeping a copy never stops or delays the email itself: any problem here is logged and the email goes anyway.
"""
import logging
import re
from uuid import NAMESPACE_URL, uuid5

from django.core import signing
from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)

GO = re.compile(r"/go/(stop/)?([A-Za-z0-9_:.\-]+)/")
PRIVATE = re.compile(r"/(join/account|invitations/accept|invitations/appointments/review|invitations/appointments/activate|login/reset|login/link)/[A-Za-z0-9_:\-.]+(/[A-Za-z0-9_:\-.]+)?/?")
SAFE = {"join/account": "/join/", "invitations/accept": "/login/", "invitations/appointments/review": "/login/",
        "invitations/appointments/activate": "/login/", "login/reset": "/login/reset/", "login/link": "/login/link/"}
BODY = re.compile(r"<body[^>]*>(.*)</body>", re.S | re.I)
HIDDEN = re.compile(r'<div style="display:none[^"]*">.*?</div>', re.S)


def redact(value):
    from .emails import GO_SALT

    def opened(match):
        if match.group(1):
            return "/dashboard/"
        try:
            _, path = signing.loads(match.group(2), salt=GO_SALT)
        except (signing.BadSignature, ValueError, TypeError):
            return "/dashboard/"
        return path if isinstance(path, str) and path.startswith("/") and not path.startswith("//") else "/dashboard/"

    value = GO.sub(opened, value or "")
    return PRIVATE.sub(lambda match: SAFE[match.group(1)], value)


def fragment(html):
    """The visible part of a whole email page: what is inside <body>, without the hidden preview line."""
    found = BODY.search(html or "")
    return HIDDEN.sub("", found.group(1) if found else (html or "")).strip()


def sender():
    from config.accounts.models import Role, RoleAssignment, Scope
    return (RoleAssignment.objects.filter(role=Role.MANAGEMENT, scope=Scope.ECOSYSTEM, active=True, identity__development_only=False)
            .select_related("identity").order_by("pk").first())


def keep(key, address, subject, html, text="", *, provider_id="", kind="", sent_at=None, status="sent", identity=None, by=None):
    """File one sent email in Sent. Doing it twice for the same email changes nothing."""
    from config.operations.models import MailDelivery, SharedMail
    mail_key = uuid5(NAMESPACE_URL, f"https://diginorth.net/sent/{key}")
    try:
        # One savepoint for all of it, so a problem here cannot spoil whatever the caller is in the middle of.
        with transaction.atomic():
            if not address or SharedMail.objects.filter(key=mail_key).exists():
                return None
            # The mail service's receipt is unique to one email, so an email already in Sent is never filed again.
            if provider_id and MailDelivery.objects.filter(provider_id=provider_id[:100]).exists():
                return None
            by = by or sender()
            when = sent_at or timezone.now()
            mail = SharedMail.objects.create(
                key=mail_key, folder="sent", address=address[:320], subject=(subject or "")[:255], body=redact(text), html=redact(fragment(html)),
                author=by.identity if by else None, workspace=by, recipients=[address], individual=True, unread=False,
                provider_id=(provider_id or "")[:100], compose={"automatic": kind},
            )
            MailDelivery.objects.create(mail=mail, email=address[:320], identity=identity, status=status, provider_id=(provider_id or "")[:100],
                                        subject=(subject or "")[:255], sent_at=when, due=when)
            SharedMail.objects.filter(pk=mail.pk).update(created=when)
        return mail
    except Exception:
        logger.exception("Could not file a sent email in Sent (%s).", key)
        return None
