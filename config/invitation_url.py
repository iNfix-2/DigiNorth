import re
from ipaddress import ip_address
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.core.validators import URLValidator


def is_loopback(host):
    if host and host.rstrip(".").lower() == "localhost":
        return True
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


def public_origin(value, *, debug):
    try:
        url = urlsplit(value)
        port = url.port
        URLValidator(schemes=["http", "https"])(value)
    except (ValueError, ValidationError):
        raise ImproperlyConfigured("PUBLIC_BASE_URL must be a valid HTTP or HTTPS origin.") from None
    local = is_loopback(url.hostname)
    if (not url.hostname or url.username is not None or url.password is not None
            or url.path not in ("", "/") or url.query or url.fragment or port == 0
            or any(ch.isspace() or ch in "\\?#" or ord(ch) < 32 for ch in value)):
        raise ImproperlyConfigured("PUBLIC_BASE_URL must contain only the server origin and optional port.")
    if not (url.scheme == "https" and (debug or not local) or debug and local and url.scheme == "http"):
        raise ImproperlyConfigured("PUBLIC_BASE_URL requires HTTPS on a non-loopback host outside local development.")
    return f"{url.scheme}://{url.netloc}"


class RedactInvitationURL:
    pattern = re.compile(r"(/(?:invitations/accept|join/account|login/(?:link|reset))/)[^\s\"']+")

    def filter(self, record):
        message = record.getMessage()
        redacted = self.pattern.sub(r"\1[redacted]/", message)
        if redacted != message:
            record.msg, record.args = redacted, ()
        return True
