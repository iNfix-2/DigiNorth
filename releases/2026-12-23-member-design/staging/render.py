"""Render member pages from staging to plain HTML files for screenshots (review/checkpoint-a/html/).

Static files are pointed at the package's own static folder and member photos are inlined, so headless Chrome can open
the files directly. Reads staging only; changes nothing except the HTML files it writes.
"""
import base64
import os
import re
from pathlib import Path

from django.conf import settings
from django.test import Client

PACKAGE = Path("/home/digihosting/Documents/Apzs/Diginorth-member-design")
assert str(settings.DATABASES["default"]["NAME"]) == str(PACKAGE / "dev.sqlite3"), "staging only"
OUT = Path(os.environ.get("OUT") or PACKAGE / "review" / "checkpoint-a" / "html")
OUT.mkdir(parents=True, exist_ok=True)
STATIC = (PACKAGE / "new" / "config" / "static").as_uri() + "/"

from config.accounts.models import EmailIdentity

PAGES = [] if os.environ.get("ONLY") else [(slug, f"amina.{slug}@example.com", "/dashboard/") for slug in ("returning", "first", "changes", "used")]
extra = os.environ.get("PAGES", "")
for item in filter(None, extra.split(",")):
    slug, email, path = item.split("|")
    PAGES.append((slug, email, path))

for slug, email, path in PAGES:
    client = Client(HTTP_HOST="127.0.0.1")
    if email != "-":          # "-" renders the page signed out (the sign-in page)
        client.force_login(EmailIdentity.objects.get(email=email).user)
    response = client.get(path)
    if response.status_code != 200:
        print("SKIP", slug, path, response.status_code, response.get("Location", ""))
        continue
    html = response.content.decode()
    photos = {}
    for url in set(re.findall(r'src="(/dashboard/community/members/\d+/photo/|/dashboard/people/photo/[^"]*|/people/photo/[^"]*)"', html)):
        got = client.get(url)
        if got.status_code == 200:
            photos[url] = "data:image/jpeg;base64," + base64.b64encode(got.content).decode()
    own = re.findall(r'src="([^"]*own[^"]*photo[^"]*|[^"]*photo/own[^"]*)"', html)
    for url in set(own):
        got = client.get(url)
        if got.status_code == 200:
            photos[url] = "data:image/jpeg;base64," + base64.b64encode(got.content).decode()
    for url, data in photos.items():
        html = html.replace(f'src="{url}"', f'src="{data}"')
    html = html.replace('"/static/', f'"{STATIC}').replace("url(/static/", f"url({STATIC}")
    # Scripts that call the server (visits, alerts) can't run from a file; the page is static for the picture.
    html = re.sub(r'<script defer src="[^"]*(engage|alerts)\.js"[^>]*></script>', "", html)
    # The first-visit "About this page" pop-up stays in the product; pictures are taken as a returning visitor sees the page.
    html = html.replace(" data-auto ", " ").replace(" data-auto>", ">")
    (OUT / f"{slug}.html").write_text(html, encoding="utf-8")
    print(slug, len(html), "photos inlined:", len(photos))
