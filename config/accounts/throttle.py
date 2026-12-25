from datetime import timedelta
from secrets import randbelow

from django.db.models import F
from django.utils import timezone
from django.utils.crypto import salted_hmac

from .models import LoginWindow

WINDOW = timedelta(minutes=15)
# One address can be a whole hall on the same Wi-Fi, so it gets room. The limit for a single email stays tight.
IP_LIMIT = 120
APPLY_LIMIT = 60
EMAIL_PER_IP_LIMIT = 8
LINKS_PER_EMAIL = 5
BUSY = "Many people are applying right now. Your answers are still here: wait a few minutes, then press the button again."


def visitor(request):
    """Who is asking. Visitors reach the live site only through Cloudflare's tunnel, which runs on this computer, so every request
    arrives from 127.0.0.1. Cloudflare names the real visitor in this header and overwrites anything the visitor puts there."""
    address = request.META.get("REMOTE_ADDR", "unknown")
    return request.META.get("HTTP_CF_CONNECTING_IP", address) if address == "127.0.0.1" else address


def _take_attempt(key, limit, now):
    key_hash = salted_hmac("diginorth.login", key, algorithm="sha256").hexdigest()
    window, _ = LoginWindow.objects.get_or_create(
        key=key_hash, defaults={"ends_at": now + WINDOW},
    )
    if window.ends_at <= now:
        LoginWindow.objects.filter(key=key_hash, ends_at__lte=now).update(
            ends_at=now + WINDOW, attempts=0,
        )
    return bool(
        LoginWindow.objects.filter(key=key_hash, attempts__lt=limit)
        .update(attempts=F("attempts") + 1)
    )


def allow_login_attempt(request, email=None):
    now = timezone.now()
    ip = visitor(request)
    if randbelow(128) == 0:
        LoginWindow.objects.filter(ends_at__lt=now - timedelta(days=1)).delete()
    return _take_attempt(f"ip:{ip}", IP_LIMIT, now) and (
        email is None or _take_attempt(f"email:{email.lower()}:{ip}", EMAIL_PER_IP_LIMIT, now)
    )
