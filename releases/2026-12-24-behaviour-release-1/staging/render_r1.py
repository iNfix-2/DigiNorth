"""Render Release 1's screens from staging to plain HTML files for screenshots (OUT folder).

Uses the practice personas in dev.sqlite3 (Daniel Okafor, management; the Amina Yusuf members). Everything happens inside
a transaction that is rolled back, so staging keeps no trace of it. Nothing is sent: staging has no email key.
"""
import os
import re
from datetime import timedelta
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.db import transaction
from django.test import Client
from django.urls import reverse
from django.utils import timezone

PACKAGE = Path("/home/digihosting/Documents/Apzs/Diginorth-release1")
assert str(settings.DATABASES["default"]["NAME"]) == str(PACKAGE / "dev.sqlite3"), "staging only"
OUT = Path(os.environ["OUT"])
OUT.mkdir(parents=True, exist_ok=True)
STATIC = (PACKAGE / "new" / "config" / "static").as_uri() + "/"


def save(name, response, opened=None):
    html = response.content.decode().replace('"/static/', f'"{STATIC}').replace("url(/static/", f"url({STATIC}")
    html = re.sub(r'(href|src)="(file://[^"?]+)\?[^"]*"', r'\1="\2"', html)
    if opened:   # show a dialog that JavaScript would open
        html = html.replace(f'<dialog class="{opened}"', f'<dialog open class="{opened}"', 1)
    (OUT / f"{name}.html").write_text(html, encoding="utf-8")
    print(f"{name:28} {response.status_code} {len(html) // 1024} KB")


with transaction.atomic():
    from config.accounts.models import RoleAssignment
    from config.engage.models import Comment, Post, Responder
    from config.people.models import ApplicantIntake, RegistrationApproval
    manager, first, peer, other = (RoleAssignment.objects.get(pk=pk) for pk in (1, 7, 2, 3))
    member = Client(HTTP_HOST="127.0.0.1")
    member.force_login(first.identity.user)
    save("01-home-first-step", member.get(reverse("dashboard")))
    member.post(reverse("first-step"), {"who": "First-year students who live off campus", "why": "They miss morning lectures when the bus is late", "audience": "private"})
    save("02-home-after-private", member.get(reverse("dashboard")))
    save("03-work-about-once", member.get(reverse("operations:index", args=["work"])), opened="page-guide-pop")
    save("04-more-menu", member.get(reverse("dashboard")), opened="m-sheet")

    # An approved member whose application form was never sent.
    row = ApplicantIntake.objects.create(email=first.identity.email, name="Amina Yusuf", identity=first.identity,
                                         draft={"personal": {"full_name": "Amina Yusuf"}, "interests": {"interests": ["Practical projects"]}},
                                         confirmed=["personal", "interests"])
    RegistrationApproval.objects.create(intake=row, actor=manager, delivery="delivered")
    save("05-application-optional", member.get(reverse("intake-checklist")))

    # Posts waiting for a first reply, and a proposed rota with one agreed primary.
    now = timezone.now()
    for author, hours, body in ((peer, 30, "How do I start a drone project when I have no parts yet? Any first step that costs nothing?"),
                                (other, 14, "Is anyone else working on attendance? I'd like to compare notes on QR codes."),
                                (first, 2, "Testing whether sensors can tell when a classroom is empty, so lights go off.")):
        post = Post.objects.create(author=author, kind=Post.Kind.QUESTION, body=body)
        Post.objects.filter(pk=post.pk).update(created=now - timedelta(hours=hours))
    answered = Post.objects.create(author=other, kind=Post.Kind.UPDATE, body="Sharing my problem map draft for feedback from anyone.")
    Post.objects.filter(pk=answered.pk).update(created=now - timedelta(hours=40))
    Comment.objects.create(post=answered, author=peer, body="Nice start. Who did you talk to about it?")
    Comment.objects.filter(post=answered).update(created=now - timedelta(hours=31))
    today = timezone.localdate()
    Responder.objects.create(person=manager, kind="primary", starts=today, status="confirmed", created_by=manager)
    Responder.objects.create(person=peer, kind="backup", weekdays="01", starts=today, status="proposed", note="Project lead", created_by=manager)
    Responder.objects.create(person=other, kind="backup", weekdays="234", starts=today, status="asked", created_by=manager)
    staff = Client(HTTP_HOST="127.0.0.1")
    staff.force_login(manager.identity.user)
    for tab in ("queue", "rota", "report"):
        save(f"10-replies-{tab}", staff.get(reverse("reply-queue"), {"tab": tab, "days": "7"}))
    call_command("seed_research_register", "--apply", stdout=StringIO())
    for n, tab in enumerate(("overview", "release1", "community", "communication", "friction", "journeys", "register", "switches"), start=20):
        save(f"{n}-behaviour-{tab}", staff.get(reverse("behaviour"), {"tab": tab, "days": "7"}))
    from config.behaviour.models import Finding
    save("28-behaviour-register-entry", staff.get(reverse("behaviour-finding", args=[Finding.objects.get(reference="REL-1").pk])))
    transaction.set_rollback(True)
