"""Pseudonymise the throwaway MySQL copy of live data before any screenshot or count leaves it.

Refuses to run anywhere except the parity database (learning_parity on 127.0.0.1:3398). Names become "Member NN" or "Staff NN",
email addresses become userN@example.invalid, and member-written text, contact details and mail contents are replaced.
Cohort, track, project, task, page and guide names are organisational and stay. Run with: manage.py shell < this file.
"""
from django.conf import settings
from django.db import transaction

db = settings.DATABASES["default"]
assert db["ENGINE"].endswith("mysql") and db["NAME"] == "learning_parity" and str(db["PORT"]) == "3398", "not the parity copy"

from django.contrib.auth import get_user_model
from config.accounts.models import EmailIdentity, DigiMailIdentity, RoleAssignment
from config.accounts.models import Role
from config.people import models as P
from config.operations import models as O
from config.engage import models as E

User = get_user_model()


def blank(model, *fields, value=""):
    return model.objects.update(**{f: value for f in fields})


def masked(address, local):
    """A masked address that keeps a test domain, so test accounts are still recognised as test accounts.
    (Found on 24 Dec: masking every address as example.invalid made one practice account count as a member.)"""
    from config.behaviour.populations import TEST_DOMAINS
    domain = (address or "").rsplit("@", 1)[-1].lower()
    return f"{local}@{domain if domain in TEST_DOMAINS else 'example.invalid'}"


with transaction.atomic():
    staff_users = set(RoleAssignment.objects.exclude(role=Role.MEMBER).values_list("identity__user_id", flat=True))
    m = s = 0
    for u in User.objects.order_by("pk"):
        if u.pk in staff_users:
            s += 1; u.first_name, u.last_name = "Staff", f"{s:02d}"
        else:
            m += 1; u.first_name, u.last_name = "Member", f"{m:02d}"
        u.username, u.email = f"user{u.pk}", masked(u.email, f"user{u.pk}")
        u.save(update_fields=["first_name", "last_name", "username", "email"])
    for e in EmailIdentity.objects.all():
        e.email = masked(e.email, f"user{e.user_id or e.pk}"); e.save(update_fields=["email"])
    for d in DigiMailIdentity.objects.all():
        d.subject = f"subject-{d.pk}"; d.save(update_fields=["subject"])

    blank(P.Profile, "phone", "location", "institution", "department", "occupation", "biography")
    blank(P.Application, "statement", value="[statement hidden]")
    blank(P.AuditEvent, "reason")
    for a in P.PortalApplication.objects.all():
        a.full_name, a.email = f"Applicant {a.pk:02d}", f"applicant{a.pk}@example.invalid"
        a.phone = a.whatsapp = a.state = a.city = a.institution = ""
        a.save()
    for i in P.PortalIdea.objects.all():
        i.title = f"Idea {i.pk:02d}"; i.save(update_fields=["title"])
    blank(P.PortalEvent, "note", "message")
    # Learning (Release 2) reads these. Topics and level are categories and stay; written answers are hidden, and the
    # participation answers keep their keys ("Mentor others") so mentor candidates are still found.
    skill_text = [f.name for f in P.PortalSkills._meta.concrete_fields if f.get_internal_type() == "TextField"]
    blank(P.PortalSkills, *skill_text, value="[answer hidden]")
    for c in P.PortalCommitment.objects.all():
        c.participation = {key: "[answer hidden]" for key in (c.participation or {})}
        c.motivation = c.goals = c.contribution = "[answer hidden]"
        c.save(update_fields=["participation", "motivation", "goals", "contribution"])
    for i in P.ApplicantIntake.objects.all():
        i.name, i.email = f"Applicant {i.pk:02d}", f"intake{i.pk}@example.invalid"; i.save(update_fields=["name", "email"])

    blank(O.Submission, "title", "notes", "comments", "link", value="")
    blank(O.CoordinationNote, "notes")
    blank(O.SharedMail, "address", "subject", "body", "recipients", "cc", "bcc", "filename", "html", value="")
    O.SharedMail.objects.update(incoming_files=[]) if hasattr(O.SharedMail, "incoming_files") else None
    for c in O.MailContact.objects.all():
        c.name, c.email = f"Contact {c.pk:03d}", f"contact{c.pk}@example.invalid"; c.save(update_fields=["name", "email"])
    blank(O.ContactAcquisition, "phone", "institution", "location")
    for d in O.MailDelivery.objects.all():
        d.email, d.name, d.subject, d.reason = f"delivery{d.pk}@example.invalid", "", "[subject hidden]", ""
        d.context = {} if isinstance(d.context, (dict, type(None))) else ""
        d.save()
    blank(O.Notice, "title", "body", "link", value="")
    blank(O.Meeting, "online_url")

    for e in E.Email.objects.all():
        e.address, e.subject, e.html, e.text = f"user{e.workspace_id or e.pk}@example.invalid", f"[{e.kind} email]", "", ""
        e.save(update_fields=["address", "subject", "html", "text"])
    blank(E.JoinRequest, "message", value="[message hidden]")
    for p in E.Post.objects.all():
        p.body, p.link = f"Post {p.pk:02d} (text hidden)", ""; p.save(update_fields=["body", "link"])
    for c in E.Comment.objects.all():
        c.body = f"Reply {c.pk:02d} (text hidden)"; c.save(update_fields=["body"])
    blank(E.Responder, "note")

    # Photos and other uploads kept in the database as bytes.
    from django.apps import apps
    from django.db import models as M
    cleared = 0
    for model in apps.get_models():
        for f in model._meta.concrete_fields:
            if isinstance(f, M.BinaryField):
                # Nullable bytes are removed; required ones (application PDFs) become empty, so "has a PDF" stays true.
                cleared += model.objects.exclude(**{f.name + "__isnull": True}).update(**{f.name: None if f.null else b""})
    print("binary fields cleared:", cleared)

print("pseudonymised:", m, "member users,", s, "staff users; posts", E.Post.objects.count(), "replies", E.Comment.objects.count())
