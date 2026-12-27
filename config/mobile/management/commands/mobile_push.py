"""Poll committed unread notices. A claim survives uncertain provider responses."""

from datetime import timedelta
import json
import logging
import os
from os import environ
from pathlib import Path
import time

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q
from django.utils import timezone

from config.accounts.access import available_roles
from config.engage.alerts import quiet
from config.operations.models import Notice
from config.operations.services import preference_enabled
from config.mobile.models import DeviceSession, PushReceipt


class Gone(Exception):
    """The phone removed the app or turned notifications off, so its token will never work again."""


APPLE = ("APNS_TEAM_ID", "APNS_KEY_ID", "APNS_KEY_FILE", "APNS_TOPIC")
# Apple refuses a sign-in token older than an hour, and senders who renew it more than once in 20 minutes.
APPLE_TOKEN_AGE = 45 * 60


def apple_token():
    """Reuse one token between runs. It is kept beside the key, readable only by the same account."""
    import jwt

    team, key, path = environ["APNS_TEAM_ID"], environ["APNS_KEY_ID"], Path(environ["APNS_KEY_FILE"])
    kept, now = path.with_name(path.name + ".token"), int(time.time())
    try:
        saved = json.loads(kept.read_text())
        if saved["key"] == [team, key] and 0 <= now - saved["at"] < APPLE_TOKEN_AGE:
            return saved["token"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    token = jwt.encode({"iss": team, "iat": now}, path.read_bytes(), algorithm="ES256", headers={"kid": key})
    fresh = kept.with_name(kept.name + ".new")
    fresh.unlink(missing_ok=True)
    with open(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
        json.dump({"key": [team, key], "at": now, "token": token}, file)
    fresh.replace(kept)
    return token


def apple_post(push_token, payload):
    import httpx

    sandbox = environ.get("APNS_SANDBOX", "1") == "1"
    host = "api.sandbox.push.apple.com" if sandbox else "api.push.apple.com"
    # The address holds the phone's token, so it stays out of the log.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    with httpx.Client(http2=True, timeout=10) as client:
        return client.post(
            f"https://{host}/3/device/{push_token}",
            headers={
                "authorization": "bearer " + apple_token(),
                "apns-topic": environ["APNS_TOPIC"],
                "apns-push-type": "alert",
            },
            json=payload,
        )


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
        try:
            messaging.send(
                messaging.Message(
                    token=session.push_token,
                    data=data,
                    notification=messaging.Notification(title=title, body=body),
                )
            )
        except messaging.UnregisteredError:
            raise Gone from None
    elif session.platform == "ios":
        response = apple_post(
            session.push_token, {"aps": {"alert": {"title": title, "body": body}}, **data}
        )
        if response.status_code == 410:
            raise Gone
        response.raise_for_status()
    else:
        raise ValueError("Unknown platform")


def deliver(now):
    if quiet(now):
        return 0
    sent, uncertain = 0, []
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
            except Gone:
                DeviceSession.objects.filter(
                    pk=device.pk, push_token=device.push_token
                ).update(push_token="", push_enabled=False)
                continue
            except Exception as exc:
                # One phone's failure must not stop everyone else's notification.
                uncertain.append(f"{receipt.pk} ({type(exc).__name__})")
                continue
            receipt.sent = timezone.now()
            receipt.save(update_fields=["sent"])
            sent += 1
    if uncertain:
        raise CommandError(
            f"Sent {sent}. Uncertain deliveries: {', '.join(uncertain[:20])}. Check provider before retrying."
        )
    return sent


def apple_check():
    """Write to a phone that cannot exist. Apple checks the key first, so its answer proves the key works."""
    missing = [name for name in APPLE if not environ.get(name)]
    if missing:
        return "iPhone is not set up: " + ", ".join(missing) + " not set."
    sandbox = environ.get("APNS_SANDBOX", "1") == "1"
    try:
        response = apple_post("0" * 64, {"aps": {"alert": "Check"}})
        reason = str(response.json().get("reason", ""))[:60]
    except ImportError:
        raise CommandError("Install config/mobile/requirements-push.txt for iPhone.") from None
    except Exception as exc:
        raise CommandError(f"Apple could not be checked ({type(exc).__name__}).") from None
    if response.status_code != 400 or reason != "BadDeviceToken":
        raise CommandError(f"Apple did not accept the key: {response.status_code} {reason}.")
    phones = DeviceSession.objects.filter(
        push_enabled=True, platform="ios", expires__gt=timezone.now()
    ).exclude(push_token="")
    return (
        f"Apple accepted the key ({'TEST service, set APNS_SANDBOX=0 for the real app' if sandbox else 'live service'}). "
        f"Nothing was delivered. iPhones with notifications on: {phones.count()}."
    )


def check():
    """Ask Firebase to validate a message without delivering it. Proves the key, the project and the network."""
    try:
        import firebase_admin
        from firebase_admin import messaging
    except ImportError:
        raise CommandError(
            "firebase-admin is not installed. Install config/mobile/requirements-push.txt."
        ) from None
    key = environ.get("GOOGLE_APPLICATION_CREDENTIALS", "")
    if not key:
        raise CommandError("GOOGLE_APPLICATION_CREDENTIALS is not set.")
    try:
        with open(key, "rb"):
            pass
    except OSError as exc:
        raise CommandError(f"The Firebase key cannot be read ({type(exc).__name__}).") from None
    try:
        app = firebase_admin.get_app()
    except ValueError:
        app = firebase_admin.initialize_app()
    try:
        messaging.send(
            messaging.Message(
                topic="diginorth-check",
                notification=messaging.Notification(title="DigiNorth", body="Check"),
            ),
            dry_run=True,
        )
    except Exception as exc:
        # The class says what is wrong. The message could hold details of the key.
        raise CommandError(
            f"Firebase did not accept the check ({type(exc).__name__})."
        ) from None
    phones = DeviceSession.objects.filter(
        push_enabled=True, platform="android", expires__gt=timezone.now()
    ).exclude(push_token="")
    return (
        f"Firebase accepted the key for {app.project_id}. Nothing was delivered. "
        f"Android phones with notifications on: {phones.count()}."
    )


class Command(BaseCommand):
    help = "Send unread personal notices to the phones that asked for them. Run every minute."

    def add_arguments(self, parser):
        parser.add_argument(
            "--check",
            action="store_true",
            help="Test the Firebase and Apple keys without sending anything to anyone.",
        )

    def handle(self, **options):
        if options["check"]:
            self.stdout.write(check())
            self.stdout.write(apple_check())
            return
        if environ.get("DIGINORTH_PUSH_ENABLED") != "1":
            raise CommandError("Mobile delivery disabled.")
        self.stdout.write(str(deliver(timezone.now())))
