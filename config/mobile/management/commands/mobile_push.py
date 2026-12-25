"""Poll committed unread notices. A claim survives uncertain provider responses."""

from datetime import timedelta
from os import environ
from pathlib import Path
import time
import logging

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q
from django.utils import timezone

from config.accounts.access import available_roles
from config.engage.alerts import quiet
from config.operations.models import Notice
from config.operations.services import preference_enabled
from config.mobile.models import DeviceSession, PushReceipt


def send(session, notice):
    title, body = "DigiNorth", "You have a new update."
    data = {"notice": str(notice.pk)}
    if session.platform == "android":
        import firebase_admin
        from firebase_admin import messaging

        try:
            firebase_admin.get_app()
        except ValueError:
            firebase_admin.initialize_app()
        messaging.send(
            messaging.Message(
                token=session.push_token,
                data=data,
                notification=messaging.Notification(title=title, body=body),
            )
        )
    elif session.platform == "ios":
        import httpx
        import jwt

        bearer = jwt.encode(
            {"iss": environ["APNS_TEAM_ID"], "iat": int(time.time())},
            Path(environ["APNS_KEY_FILE"]).read_bytes(),
            algorithm="ES256",
            headers={"kid": environ["APNS_KEY_ID"]},
        )
        host = (
            "api.sandbox.push.apple.com"
            if environ.get("APNS_SANDBOX", "1") == "1"
            else "api.push.apple.com"
        )
        logging.getLogger("httpx").setLevel(logging.WARNING)
        with httpx.Client(http2=True, timeout=10) as client:
            response = client.post(
                f"https://{host}/3/device/{session.push_token}",
                headers={
                    "authorization": "bearer " + bearer,
                    "apns-topic": environ["APNS_TOPIC"],
                    "apns-push-type": "alert",
                },
                json={"aps": {"alert": {"title": title, "body": body}}, **data},
            )
            response.raise_for_status()
    else:
        raise ValueError("Unknown platform")


def deliver(now):
    if quiet(now):
        return 0
    sent = 0
    rows = (
        Notice.objects.filter(
            workspace__in=available_roles(),
            read=None,
            created__gt=now - timedelta(minutes=14),
            email_deliveries__isnull=True,
        )
        .filter(
            Q(event_key__startswith="engage:")
            | Q(event_key__startswith="studio:")
            | Q(event_key__startswith="community:comment:")
        )
        .select_related("workspace__identity__user")
        .order_by("pk")
    )
    for n in rows:
        if not preference_enabled(n.workspace, n.module, "in_app"):
            continue
        user = n.workspace.identity.user
        sessions = DeviceSession.objects.filter(
            user=user,
            auth_hash=user.get_session_auth_hash(),
            expires__gt=now,
            push_enabled=True,
            platform__in=["ios", "android"],
        ).exclude(push_token="")
        for device in sessions:
            receipt, created = PushReceipt.objects.get_or_create(
                notice=n, session=device
            )
            if not created or not Notice.objects.filter(pk=n.pk, read=None).exists():
                continue
            if not sessions.filter(pk=device.pk, push_token=device.push_token).exists():
                continue
            try:
                send(device, n)
            except Exception as exc:
                raise CommandError(
                    f"Delivery {receipt.pk} uncertain ({type(exc).__name__}). Check provider before retrying."
                ) from None
            receipt.sent = timezone.now()
            receipt.save(update_fields=["sent"])
            sent += 1
    return sent


class Command(BaseCommand):
    def handle(self, **options):
        if environ.get("DIGINORTH_PUSH_ENABLED") != "1":
            raise CommandError("Mobile delivery disabled.")
        self.stdout.write(str(deliver(timezone.now())))
