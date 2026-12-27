"""Publish only the configured, signed release identity. Never trust a debug signer."""

import os
import re
from django.http import Http404, JsonResponse
from django.views.decorators.http import require_GET

APP_ID = "net.diginorth.mobile"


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
                    "package_name": APP_ID,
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
                        "appID": f"{team}.{APP_ID}",
                        "paths": ["/join/account/*", "/login/link/?*"],
                    }
                ],
            }
        }
    )
