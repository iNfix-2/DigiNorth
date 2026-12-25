"""Render the application's idea step, the review step after skipping it, and the onboarding checklist, from staging, to plain
HTML files for screenshots (OUT folder). A throwaway applicant is registered inside a transaction that is rolled back."""
import os
import re
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from django.conf import settings
from django.db import transaction
from django.test import Client
from django.urls import reverse

PACKAGE = Path("/home/digihosting/Documents/Apzs/Diginorth-ideaskip")
assert str(settings.DATABASES["default"]["NAME"]) == str(PACKAGE / "dev.sqlite3"), "staging only"
OUT = Path(os.environ["OUT"])
OUT.mkdir(parents=True, exist_ok=True)
STATIC = (PACKAGE / "new" / "config" / "static").as_uri() + "/"
COMMITMENT = {"motivation": "Collaborate", "hours": 4, "availability": "Flexible", "mode": "Hybrid", "processing": True,
              "guidelines": True, "updates": "no", "goals": "Build", "contribution": "Testing", "activities": ["Community events"],
              "beginner_support": "Guidance"}


def save(name, response):
    html = response.content.decode().replace('"/static/', f'"{STATIC}').replace("url(/static/", f"url({STATIC}")
    html = re.sub(r'(href|src)="(file://[^"?]+)\?[^"]*"', r'\1="\2"', html)
    (OUT / f"{name}.html").write_text(html, encoding="utf-8")
    print(name, response.status_code, len(html))


with transaction.atomic():
    client = Client(HTTP_HOST="127.0.0.1")
    personal = {"full_name": "Amara Bello", "email": "amara.render@example.com", "phone": "+234 800 1234567",
                "institution": "Air Force Institute of Technology (AFIT), Kaduna", "field": "Computer Science", "current_status": "Undergraduate"}
    with patch("config.people.intake.deliver_email", return_value={"id": "render"}):
        client.post("/join/", {**personal, "consent": "on"})
    # The account email waits for the save, which never comes here: make the account the way the emailed link does.
    from uuid import uuid4
    from django.contrib.auth import get_user_model
    from config.accounts.models import EmailIdentity
    from config.people.models import ApplicantIntake
    row = ApplicantIntake.objects.get(email=personal["email"])
    user = get_user_model().objects.create_user(username=uuid4().hex, email=row.email, first_name="Amara", last_name="Bello")
    row.identity = EmailIdentity.objects.create(user=user, email=row.email)
    row.save(update_fields=["identity"])
    client.force_login(user)
    client.post(reverse("portal-step", args=["interests"]), {"interests": ["Idea development", "Practical projects"]})
    save("idea", client.get(reverse("portal-step", args=["idea"])))
    client.post(reverse("portal-step", args=["idea"]), {"skip": "later"})
    save("checklist", client.get(reverse("intake-checklist")))
    client.post(reverse("portal-step", args=["commitment"]), COMMITMENT)
    save("review", client.get(reverse("portal-step", args=["review"])))
    save("idea-after-skip", client.get(reverse("portal-step", args=["idea"])))
    transaction.set_rollback(True)
