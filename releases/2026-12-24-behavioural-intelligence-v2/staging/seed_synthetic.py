# Staging only: fill the private staging database (dev.sqlite3) with synthetic, fictional records so every
# Behavioural Intelligence screen has something to show for the visual comparison. Run with the package env.sh:
#   cd new && . ../env.sh && $PY manage.py shell < ../staging/seed_synthetic.py
# Refuses to run against anything but the staging SQLite file, and only on an empty database.
import os
import random
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.contrib.auth import get_user_model
from django.utils import timezone

db = str(settings.DATABASES["default"].get("NAME", ""))
assert settings.DATABASES["default"]["ENGINE"].endswith("sqlite3") and db.endswith("Diginorth-behavioural-intelligence-v2/dev.sqlite3"), db

from config.accounts.models import EmailIdentity, Role, RoleAssignment, Scope
from config.behaviour.models import Finding
from config.engage.models import Challenge, Cheer, Comment, Contribution, Draft, Email, JoinRequest, Opening, Post, Question, Responder, Visit
from config.guide.models import GuideEvent
from config.operations import models as m, policies as p
from config.people.models import ApplicantIntake, Capability, Membership, RegistrationApproval, WorkspaceGrant

assert not RoleAssignment.objects.exists(), "The staging database is not empty. Recreate it first."
WAT = ZoneInfo("Africa/Lagos")
rng = random.Random(20261224)
now = timezone.now()
today = timezone.localtime(now).date()
T0 = datetime.combine(today - timedelta(days=3), time(21, 38), tzinfo=WAT)
User = get_user_model()
password = os.environ.get("STAGING_PASSWORD") or "staging-" + "".join(rng.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(14))


def person(first, last, role, scope=Scope.ECOSYSTEM, login=False):
    slug = f"{first}.{last}".lower().replace(" ", "")
    user = User.objects.create_user(username=slug, first_name=first, last_name=last, password=password if login else None)
    if not login:
        user.set_unusable_password()
        user.save()
    identity = EmailIdentity.objects.create(user=user, email=f"{slug}@staging.example")
    return RoleAssignment.objects.create(identity=identity, role=role, scope=scope, is_default=True)


def stamp(model, pk, field, when):
    model.objects.filter(pk=pk).update(**{field: when})


manager = person("Review", "Manager", Role.MANAGEMENT, login=True)
for capability in set(Capability.values) | set(p.GRANTS.values()):
    WorkspaceGrant.objects.get_or_create(workspace=manager, capability=capability)
facilitator = person("Ada", "Okon", Role.AMBASSADOR)
mentor = person("Musa", "Bello", Role.MANAGEMENT)

FIRST = ["Chidinma", "Halima", "Emeka", "Zara", "Obinna", "Hadiza", "Kelechi", "Ngozi", "Yusuf", "Adaeze", "Ibrahim", "Funmi",
         "Sani", "Tobi", "Rukayya", "Uche", "Bola", "Aisha", "Chuka", "Jumoke", "Idris", "Nneka", "Segun", "Fatima", "Kunle",
         "Amaka", "Bashir", "Ifeoma", "Lami", "Dayo", "Hauwa", "Nonso", "Rahma", "Femi", "Zainab", "Tochi"]
LAST = ["Eze", "Garba", "Nwankwo", "Abdullahi", "Okeke", "Lawal", "Ogbu", "Adeyemi", "Danjuma", "Okafor", "Sule", "Bakare",
        "Usman", "Ojo", "Shehu", "Nnadi", "Afolabi", "Musa", "Obi", "Balogun", "Yakubu", "Chukwu", "Ade", "Aminu", "Olaniyan",
        "Onyeka", "Haruna", "Ibe", "Gambo", "Akande", "Tanko", "Mba", "Isah", "Oke", "Kabir", "Udo"]
members = [person(f, l, Role.MEMBER) for f, l in zip(FIRST, LAST)]

program = m.ProgramReference.objects.create(scope=Scope.ECOSYSTEM, name="DigiNorth Foundations")
version = m.ProgramVersion.objects.create(program=program, number=1, objectives="Find a problem and build a first prototype.", active=True)
cohort = m.Cohort.objects.create(scope=Scope.ECOSYSTEM, created_by=manager, title="Foundations", version=version,
                                 starts=today - timedelta(days=10), ends=today + timedelta(days=60), capacity=60, status="active")
for w in members[:34]:
    m.Enrollment.objects.create(cohort=cohort, member=Membership.objects.get(identity=w.identity, scope=Scope.ECOSYSTEM))

# Visit tracking begins at T0 (a staff visit), then members' activity over the next three days.
Visit.objects.create(workspace=manager, page="home", path="/dashboard/", started=T0, seconds=40)
PAGES = ["home", "work", "community-feed", "record-task", "programs", "meetings", "challenge", "open-projects", "notifications", "people"]
visitors = members[:22]
returning = set(range(12))
sessions = []
for i, w in enumerate(visitors):
    days = [1, 2, 3] if i < 6 else [1, 3] if i < 12 else [rng.choice([1, 2, 3])]
    for day in days:
        start = datetime.combine(T0.date() + timedelta(days=day), time(rng.choice([7, 9, 12, 14, 17, 19, 21]), rng.randrange(60)), tzinfo=WAT)
        if start >= now:
            start = now - timedelta(hours=rng.randrange(2, 10))
        source = rng.choice(["", "", "", "news", "weekly", "alert"]) if day > 1 else ""
        at = start
        for k in range(rng.randint(1, 5)):
            Visit.objects.create(workspace=w, page=PAGES[0] if k == 0 else rng.choice(PAGES), path="/dashboard/", started=at,
                                 seconds=rng.randint(20, 300), source=source if k == 0 else "")
            at += timedelta(minutes=rng.randint(2, 9))
        sessions.append((w, start))
        for _ in range(rng.choice([0, 1, 2, 3])):
            GuideEvent.objects.create(identity=w.identity, role="member", kind="guide_auto", page=rng.choice(PAGES))
            stamp(GuideEvent, GuideEvent.objects.latest("pk").pk, "created", start + timedelta(minutes=1))

BODIES = ["A simpler way to check lab attendance", "Mapping transport costs to campus", "Finding a quiet place to study",
          "An offline reading list for low data", "Reducing food waste in the hostel", "A noticeboard for shared equipment"]
posts = []
for i, (w, body) in enumerate(zip(members[:6], BODIES)):
    row = Post.objects.create(author=w, body=body)
    stamp(Post, row.pk, "created", T0 + timedelta(hours=14 + i * 9))
    posts.append(Post.objects.get(pk=row.pk))
for who, on, hours in ((members[7], posts[0], 6), (members[2], posts[1], 20), (facilitator, posts[2], 30)):
    c = Comment.objects.create(post=on, author=who, body="Thanks for sharing. Who would use this first?")
    stamp(Comment, c.pk, "created", on.created + timedelta(hours=hours))
for who, on in ((members[3], posts[0]), (members[6], posts[1]), (members[8], posts[0]), (members[4], posts[5])):
    c = Cheer.objects.create(post=on, member=who)
    stamp(Cheer, c.pk, "created", on.created + timedelta(hours=3))
meeting = m.Meeting.objects.create(scope=Scope.ECOSYSTEM, created_by=manager, title="Foundations check-in", purpose="Meet the cohort",
                                   starts=now + timedelta(days=4), ends=now + timedelta(days=4, hours=1),
                                   status=m.Meeting.Status.SCHEDULED, audience=m.Meeting.Audience.INVITED)
for who, hours in ((members[3], 40), (members[8], 55)):
    m.Registration.objects.create(meeting=meeting, participant=who, response="accepted", responded=T0 + timedelta(hours=hours))
for w in members[12:22]:
    m.Registration.objects.create(meeting=meeting, participant=w)

due = datetime(2027, 1, 15, 23, 59, tzinfo=WAT)
for i, w in enumerate(members[:34]):
    task = m.Task.objects.create(scope=Scope.ECOSYSTEM, created_by=manager, title="Week 1: Problem mapping", assignee=w, reviewer=manager,
                                 due=due, status=m.Task.Status.SUBMITTED if i == 5 else m.Task.Status.ASSIGNED, assigned=T0 - timedelta(days=2))
    if i in (0, 3, 5, 9):
        d = Draft.objects.create(task=task, author=w, form="week1", data={"who": "Students who commute", "why": "Costs change every day"})
        Contribution.objects.create(workspace=w, kind="draft", object_type="task", object_id=task.pk, at=T0 + timedelta(hours=20 + i * 6),
                                    key=f"draft:{task.pk}:{w.pk}")

challenge = Challenge.objects.create(title="Fix one thing on campus", brief="Share one small fix.", starts=now - timedelta(days=5),
                                     ends=now + timedelta(days=9), created_by=manager)
for w in members[6:9]:
    row = Post.objects.create(author=w, body="My challenge entry", challenge=challenge, kind="entry")
    stamp(Post, row.pk, "created", T0 + timedelta(hours=30))

stage = m.ProjectStage.objects.create(scope=Scope.ECOSYSTEM, position=1, name="Prototype")
for title in ("Campus resource map", "Transport cost tracker", "Hostel food share"):
    project = m.Project.objects.create(scope=Scope.ECOSYSTEM, created_by=manager, title=title, objectives="A first prototype.", stage=stage, lead=mentor)
    Opening.objects.create(project=project, looking_for="Someone curious", roles="Researcher\nDesigner", opened_by=manager)
JoinRequest.objects.create(project=m.Project.objects.first(), member=members[10], message="I would like to help.")

KINDS = (("news", 60, 6), ("weekly", 34, 7), ("alert", 5, 2))
for kind, count, clicks in KINDS:
    for i in range(count):
        w = members[i % 36]
        sent = T0 + timedelta(hours={"news": 12, "weekly": 34, "alert": 50}[kind] + (i % 3))
        e = Email.objects.create(kind=kind, key=f"{kind}:{i}", workspace=w, address=w.identity.email, subject="Staging", html="", text="",
                                 status="failed" if i in (3, 17) else "delivered" if i % 4 else "accepted", sent=sent,
                                 clicked=sent + timedelta(hours=2) if i < clicks else None)
        stamp(Email, e.pk, "created", sent - timedelta(minutes=5))

INTAKES = [("questions", True), ("questions", False), ("questions", True), ("no_pdf", True), ("no_pdf", False), ("skipped", False),
           ("past_idea", True), ("no_idea", False)]
for i, (kind, early) in enumerate(INTAKES):
    interests = ["Idea development"] if kind != "no_idea" else ["Skills development"]
    draft = {"personal": {"phone": ""}, "interests": {"interests": interests}}
    confirmed = ["personal", "interests"]
    if kind == "no_pdf":
        draft["idea"] = {"title": "A campus idea", "problem": "Something worth solving"}
        confirmed.append("idea")
    if kind == "skipped":
        draft["idea"] = {"later": True}
        confirmed.append("idea")
    if kind == "past_idea":
        draft["idea"] = {"title": ""}
        confirmed.append("idea")
    requested = (T0 - timedelta(days=2)) if early else (now - timedelta(hours=3 + i))
    row = ApplicantIntake.objects.create(email=f"applicant{i}@staging.example", name=f"{FIRST[i]} Applicant", draft=draft, confirmed=confirmed,
                                         requested=requested)
    if i == 2:
        RegistrationApproval.objects.create(intake=row, actor=manager)

for offset in range(4):
    day = today + timedelta(days=offset)
    Responder.objects.create(person=facilitator if offset % 2 == 0 else mentor, kind="primary", weekdays=str(day.weekday()), starts=day, ends=day,
                             status="proposed", created_by=manager)
    Responder.objects.create(person=manager, kind="backup", weekdays=str(day.weekday()), starts=day, ends=day, status="proposed", created_by=manager)

for prompt in ("What campus problem would you solve first?", "Who did you talk to this week?", "What surprised you?"):
    Question.objects.create(prompt=prompt, owner=facilitator, created_by=manager, status="draft", opens=now + timedelta(days=3))

created = now - timedelta(hours=2)
Finding.objects.create(reference="RR-001", kind=Finding.Kind.DISCOVERY, entry="hypothesis", title="Do replies bring people back?", issue="first_reply",
                       observation="Compare return visits after a reply with visits without one.", created_by=manager, created=created)
Finding.objects.create(reference="RR-002", kind=Finding.Kind.DISCOVERY, entry="observation", title="Most visits are on phones", issue="week1",
                       observation="Observe five volunteers attempting Week 1 on their own phones.", created_by=manager, created=created)
for ref, title, issue, change, measure in (
        ("EXP-01", "A two-minute start to Week 1", "week1", "Offer a two-line first step on My work", "Members starting Week 1 within 48 hours"),
        ("EXP-02", "A human reply within a day", "first_reply", "Duty responder answers each first post", "First posts answered within 24 hours"),
        ("EXP-03", "Show each page guide once", "guides", "Open each page guide once per member", "Automatic guide openings per session")):
    Finding.objects.create(reference=ref, kind=Finding.Kind.EXPERIMENT, title=title, issue=issue, observation="Planned", hypothesis="Planned",
                           intervention=change, success=measure, owner=manager, status=Finding.Status.PLANNED,
                           created_by=manager, created=created)
Finding.objects.create(reference="REL-1", kind=Finding.Kind.RELEASE, title="Release 1 · Member experience", observation="Release 1",
                       status=Finding.Status.READY, created_by=manager, created=created)

secret = os.path.join(os.path.dirname(db), "staging", ".manager-login")
with open(secret, "w") as fh:
    fh.write(f"{manager.identity.email}\n{password}\n")
os.chmod(secret, 0o600)
print("seeded", RoleAssignment.objects.count(), "workspaces;", Visit.objects.count(), "visits; manager login saved to", secret)
