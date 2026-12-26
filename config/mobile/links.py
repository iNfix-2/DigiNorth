"""Publish only the configured, signed release identity. Never trust a debug signer."""

import os
import re
from urllib.parse import urlsplit

from django.conf import settings
from django.http import Http404, JsonResponse
from django.views.decorators.http import require_GET

APP_ID = "net.diginorth.mobile"


def app_id(request):
    variant = os.getenv("DIGINORTH_LINK_VARIANT", "production")
    if variant == "production":
        return APP_ID
    suffix = {"preview": ".expopreview", "development": ".exposandbox"}.get(variant)
    origin = urlsplit(settings.PUBLIC_BASE_URL)
    hostname = (origin.hostname or "").rstrip(".")
    if (not suffix or origin.scheme != "https" or not hostname
            or hostname in ("diginorth.net", "www.diginorth.net")
            or request.get_host().lower().rstrip(".") != hostname):
        raise Http404
    return APP_ID + suffix


@require_GET
def android(request):
    fingerprint = os.environ.get("ANDROID_RELEASE_SHA256", "").strip().upper()
    if not re.fullmatch(r"(?:[0-9A-F]{2}:){31}[0-9A-F]{2}", fingerprint):
        raise Http404
    return JsonResponse(
        [
            {
                "relation": ["delegate_permission/common.handle_all_urls"],
                "target": {
                    "namespace": "android_app",
                    "package_name": app_id(request),
                    "sha256_cert_fingerprints": [fingerprint],
                },
            }
        ],
        safe=False,
    )


@require_GET
def apple(request):
    team = os.environ.get("APPLE_APP_PREFIX", "")
    if not re.fullmatch(r"[A-Z0-9]{10}", team):
        raise Http404
    return JsonResponse(
        {
            "applinks": {
                "apps": [],
                "details": [
                    {
                        "appID": f"{team}.{app_id(request)}",
                        "paths": ["/join/account/*", "/login/link/?*"],
                    }
                ],
            }
        }
    )
