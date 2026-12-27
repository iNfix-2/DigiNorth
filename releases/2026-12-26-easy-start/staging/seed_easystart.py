"""Staging only: made-up people for the Easy start review screenshots, on the fictional staging data.
- Zara: a member who has never posted and has no level or skills yet (hello card, About you, the first-day list).
- Amara: an applicant who has joined and set a password, ready to choose interests on the short registration.
- Tobi: started a project that is waiting for the team's quick look, with Ngozi on the team, Emeka invited, three to-dos
  and no team updates yet (they open once it's listed). Ngozi leads a second project that is already listed in Projects.
Refuses to run on anything but this package's SQLite copy. Run with: AMARA_PASSWORD=... manage.py shell < this file."""
import os
from datetime import timedelta
from uuid import uuid4

from django.conf import settings
from django.contrib.auth import get_user_model
from django.utils import timezone

db = settings.DATABASES["default"]
assert db["ENGINE"].endswith("sqlite3") and str(db["NAME"]).endswith("Diginorth-easystart/dev.sqlite3"), "not the staging copy"

from config.accounts.models import EmailIdentity, RoleAssignment
from config.behaviour.models import Event
from config.engage.models import JoinRequest, Opening, Post, ProjectTodo
from config.operations.models import Project, ProjectMember, ProjectStage
from config.people.models import ApplicantIntake, PortalApplication, Profile

now = timezone.now()
for position, name in enumerate(("Idea and research", "Prototype and experiment", "Development"), start=1):
    ProjectStage.objects.get_or_create(scope="ecosystem", demo=False, position=position, defaults={"name": name})
idea = ProjectStage.objects.get(scope="ecosystem", demo=False, position=1)
building = ProjectStage.objects.get(scope="ecosystem", demo=False, position=2)


def member(email):
    return RoleAssignment.objects.get(identity__email=email, role="member", active=True)


zara, tobi, ngozi, emeka = (member(f"{n}@staging.example") for n in ("zara.musa", "tobi.eze", "ngozi.okafor", "emeka.obi"))

# Zara: never posted, no level or skills, nothing skipped.
Post.objects.filter(author=zara).delete()
Event.objects.filter(workspace=zara, key__startswith="hello_skip:").delete()
Event.objects.filter(workspace=zara, key__startswith="about_skip:").delete()
PortalApplication.objects.filter(email=zara.identity.email).update(institution="Kaduna State University (KASU), Kaduna", field="Computer science",
                                                                     interests=["Skills development", "Practical projects"])
from config.operations.models import Notice
Notice.objects.filter(workspace=zara, read=None).update(read=now)   # an unread notice comes before the hello card
Post.objects.filter(project=Project.objects.filter(title="Solar water pump monitor").first()).delete() if Project.objects.filter(title="Solar water pump monitor").exists() else None
profile, _ = Profile.objects.get_or_create(identity=zara.identity)
profile.academic_level = ""
profile.skills = ""
profile.save()

# Amara: joined, set a password, nothing chosen yet.
email = "amara.bello@staging.example"
intake = ApplicantIntake.objects.filter(email=email).first()
if intake is None:
    user = get_user_model().objects.create_user(username=uuid4().hex, email=email, first_name="Amara", last_name="Bello",
                                                password=os.environ["AMARA_PASSWORD"])
    intake = ApplicantIntake.objects.create(email=email, name="Amara Bello", identity=EmailIdentity.objects.create(user=user, email=email))
intake.draft = {"personal": {"full_name": "Amara Bello", "phone": "+234 800 1234567", "institution": "Air Force Institute of Technology (AFIT), Kaduna",
                             "field": "Mechatronics engineering", "current_status": "Undergraduate", "email": email}}
intake.confirmed = ["personal"]
intake.save(update_fields=["draft", "confirmed"])

# Tobi's project, waiting for the team's quick look.
pump, made = Project.objects.get_or_create(title="Solar water pump monitor", defaults={
    "scope": "ecosystem", "demo": False, "created_by": tobi, "stage": idea, "lead": tobi,
    "objectives": "Farmers near us don't know when their solar pump stops working until the crops dry out. A small sensor could text them."})
if made:
    Opening.objects.create(project=pump, opened_by=tobi, closed=now, waiting_check=True, looking_for="Someone who knows a little electronics",
                           roles="Electronics\nSoftware")
    ProjectMember.objects.create(project=pump, participant=ngozi, responsibility="Team member")
    JoinRequest.objects.create(project=pump, member=emeka, invited_by=tobi, message="You did the Arduino workshop. Want to help?")
    ProjectTodo.objects.create(project=pump, title="List the parts and their prices", owner=tobi, created_by=tobi, done=now - timedelta(hours=3),
                               done_by=tobi)
    ProjectTodo.objects.create(project=pump, title="Draw the circuit for the flow sensor", owner=ngozi, created_by=tobi)
    ProjectTodo.objects.create(project=pump, title="Find a pump we can test on", created_by=ngozi)

# Ngozi's project, already listed in Projects.
found, made = Project.objects.get_or_create(title="Campus lost-and-found", defaults={
    "scope": "ecosystem", "demo": False, "created_by": ngozi, "stage": building, "lead": ngozi,
    "objectives": "Students lose ID cards and phones every week and there is no one place to report what was found."})
if made:
    Opening.objects.create(project=found, opened_by=ngozi, roles="Design\nSoftware", looking_for="A designer for the reporting screen")

# Zara's Week 1 task, not started.
from config.operations.models import Task
manager = RoleAssignment.objects.get(identity__email="review.manager@staging.example", role="management", active=True)
week1, _ = Task.objects.get_or_create(title="Week 1: Problem mapping", assignee=zara, defaults={
    "scope": "ecosystem", "created_by": manager, "reviewer": manager, "due": now + timedelta(days=12), "status": Task.Status.ASSIGNED})

print("week1 task", week1.pk, "|", "stages", ProjectStage.objects.count(), "| projects", list(Project.objects.values_list("pk", "title")), "| Amara intake", intake.pk)
