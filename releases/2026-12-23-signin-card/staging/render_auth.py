"""Render the signed-out sign-in pages from staging to plain HTML files for screenshots (OUT folder).

DigiMail sign-in is switched on for the render only, as it is on live, so its buttons show. Reads staging only.
"""
import os
import re
from pathlib import Path

from django.conf import settings
from django.test import Client, override_settings

PACKAGE = Path("/home/digihosting/Documents/Apzs/Diginorth-signin")
assert str(settings.DATABASES["default"]["NAME"]) == str(PACKAGE / "dev.sqlite3"), "staging only"
OUT = Path(os.environ["OUT"])
OUT.mkdir(parents=True, exist_ok=True)
STATIC = (PACKAGE / "new" / "config" / "static").as_uri() + "/"
PAGES = [("login", "/login/"), ("login-question", "/login/?next=/dashboard/projects/question/1/"), ("reset", "/login/reset/"),
         ("link", "/login/link/"), ("setup", "/login/setup/")]

with override_settings(DIGIMAIL_LOGIN_ENABLED=True):
    for name, path in PAGES:
        response = Client(HTTP_HOST="127.0.0.1").get(path)
        if response.status_code != 200:
            print("SKIP", name, response.status_code)
            continue
        html = response.content.decode().replace('"/static/', f'"{STATIC}').replace("url(/static/", f"url({STATIC}")
        html = re.sub(r'(href|src)="(file://[^"?]+)\?[^"]*"', r'\1="\2"', html)
        (OUT / f"{name}.html").write_text(html, encoding="utf-8")
        print(name, len(html))
