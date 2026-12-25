# Staging only: fill the private staging database (dev.sqlite3) with fictional people and learning records, so every
# Learn and Learning screen can be looked at. Run with the package env.sh, on a freshly migrated database:
#   cd new && . ../env.sh && $PY manage.py migrate && $PY manage.py shell < ../staging/seed_learning.py
# Refuses to run against anything but this package's staging SQLite file, and only on an empty database.
import os
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.utils import timezone

db = str(settings.DATABASES["default"].get("NAME", ""))
assert settings.DATABASES["default"]["ENGINE"].endswith("sqlite3") and (db.endswith("Diginorth-learning/dev.sqlite3") or db == "/dev/shm/dn-learning-staging.sqlite3"), db
assert not settings.RESEND_API_KEY if hasattr(settings, "RESEND_API_KEY") else True

from config.accounts.models import EmailIdentity, Role, RoleAssignment, Scope
from config.learning import services as s
from config.learning.models import LearningStep, MentorshipEntry
from config.operations import models as m, policies as p
from config.people.models import Capability, Membership, PortalApplication, PortalCommitment, PortalSkills, ProgramReference, WorkspaceGrant

assert not RoleAssignment.objects.exists(), "The staging database is not empty. Recreate it first."
User = get_user_model()
password = "staging-" + secrets.token_urlsafe(10)
now = timezone.now()


def person(first, last, role, login=True):
    slug = f"{first}.{last}".lower()
    user = User.objects.create_user(username=slug, first_name=first, last_name=last, password=password)
    if not login:
        user.set_unusable_password()
        user.save()
    identity = EmailIdentity.objects.create(user=user, email=f"{slug}@staging.example")
    workspace = RoleAssignment.objects.create(identity=identity, role=role, scope=Scope.ECOSYSTEM, is_default=True)
    if role == Role.MEMBER:
        Membership.objects.get_or_create(identity=identity, scope=Scope.ECOSYSTEM, defaults={"status": "active"})
    return workspace


def apply(who, topics, level, offer="", goal="Build something useful for my community", hours=6):
    membership = Membership.objects.filter(identity=who.identity).first()
    row = PortalApplication.objects.create(member=membership, interests=["Skills development"] + (["Mentor others"] if offer else []),
                                           full_name=who.identity.user.get_full_name(), email=who.identity.email, phone="+2340000000000",
                                           field="Computer science", current_status="Undergraduate", status="Approved")
    PortalSkills.objects.create(application=row, topics=topics, level=level, six_months=goal)
    PortalCommitment.objects.create(application=row, hours=hours, participation={"Mentor others": offer} if offer else {})


manager = person("Review", "Manager", Role.MANAGEMENT)
for capability in set(Capability.values) | set(p.GRANTS.values()):
    WorkspaceGrant.objects.get_or_create(workspace=manager, capability=capability)
learner = person("Zara", "Musa", Role.MEMBER)            # has a plan and a mentor
mentor = person("Tobi", "Eze", Role.MEMBER)              # an active mentor
invited = person("Ngozi", "Okafor", Role.MEMBER)         # offered to mentor; invited, hasn't answered
fresh = person("Emeka", "Obi", Role.MEMBER)              # no plan yet; arrives from Home
waiting = person("Halima", "Sule", Role.MEMBER, login=False)
asker = person("Yusuf", "Bello", Role.MEMBER, login=False)
candidate = person("Ifeoma", "Udo", Role.MEMBER, login=False)

program = ProgramReference.objects.create(scope=Scope.ECOSYSTEM, name="General Technology Foundations")
version = m.ProgramVersion.objects.create(program=program, number=1, active=True, objectives="Learn by building.")
for name in ("Software, Web and Mobile Development", "Hardware, Robotics and Embedded Systems", "Cybersecurity and Digital Safety",
             "Artificial Intelligence and Data Science", "Product Design and Digital Media", "Cloud Computing"):
    m.Track.objects.create(version=version, name=name)
web = m.Track.objects.get(name__startswith="Software")
hardware = m.Track.objects.get(name__startswith="Hardware")

call_command("load_learning_steps", "/home/digihosting/Documents/Apzs/Diginorth/release-packages/Diginorth-learning/staging/starter_paths.json", "--save")
# Two tracks approved so the member pages show a path; the rest stay drafts, as they would after loading on live.
for track in (web, hardware):
    LearningStep.objects.filter(track=track).update(status=LearningStep.Status.APPROVED, approved_by=manager, approved=now)

apply(learner, ["Web development"], "Complete beginner", goal="Publish my first website")
apply(fresh, ["Robotics and embedded systems"], "Beginner with exposure", goal="Build a line-following robot")
apply(mentor, ["Web development", "Software engineering"], "Intermediate", offer="I can teach HTML, CSS and JavaScript basics")
apply(invited, ["Electronics and hardware"], "Intermediate", offer="Arduino and basic electronics, and idea creation")
apply(candidate, ["Quantum computing"], "Intermediate", offer="Introduction to quantum computing")
apply(waiting, ["Cybersecurity"], "Complete beginner")

s.save_plan(learner, web, "beginner", "Publish my first website", 6)
steps = s.path(web)
s.answer_invite(mentor, True, tracks=[web], about="400-level computer science. I build websites for small shops.", capacity=2,
                availability="Weekday evenings")
s.invite(manager, invited, "Arduino and basic electronics, and idea creation")

request = s.ask_for_mentor(learner, goal="I'm new to web development and want someone to look at my first site and tell me what to learn next.",
                           track=web, help=["Review my work", "Plan what to learn"], when="Evenings after 6pm")
match = s.propose(manager, request, mentor, "You both started with HTML; Zara is a complete beginner.")
s.answer_match(mentor, match, True)
s.add_entry(learner, match, MentorshipEntry.Kind.NOTE, "Hello Tobi! Thank you for agreeing. I want to publish a page about my school's study group.")
s.add_entry(mentor, match, MentorshipEntry.Kind.PLAN, "Great idea. Plan: finish steps 1 and 2 this week, then send me your page. We'll look at it together.")
s.finish_step(learner, steps[0], "I made a page with a heading, a list of our meeting days and a link to the WhatsApp group rules.", share=True)
s.add_entry(learner, match, MentorshipEntry.Kind.QUESTION, "My image doesn't show up. I used <img src=\"photo.jpg\">. What am I missing?")
s.set_meeting(mentor, match, (timezone.localtime(now) + timedelta(days=2)).replace(hour=18, minute=0, second=0, microsecond=0), "Google Meet")

s.ask_for_mentor(waiting, goal="I want to start in cybersecurity but don't know where to begin.", help=["Plan what to learn"],
                 track=m.Track.objects.get(name__startswith="Cyber"))
s.save_plan(asker, hardware, "beginner")
s.ask_help(asker, "In the Tinkercad simulator my LED doesn't light. I put a 220 ohm resistor in. What else should I check?",
           step=s.path(hardware)[0])

secret = "/home/digihosting/Documents/Apzs/Diginorth/release-packages/Diginorth-learning/staging/.logins"
with open(secret, "w") as fh:
    for who in (manager, learner, mentor, invited, fresh):
        fh.write(f"{who.identity.email} {password}\n")
os.chmod(secret, 0o600)
print("seeded", RoleAssignment.objects.count(), "workspaces;", LearningStep.objects.count(), "steps; logins in", secret)
