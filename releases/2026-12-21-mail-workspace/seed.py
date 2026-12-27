"""Sample data for the private copy only: made-up people, a cohort, tasks, a meeting, a project, an announcement and applications."""
import random
from datetime import timedelta
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.utils import timezone

from config.accounts.models import EmailIdentity, Role, RoleAssignment, Scope
from config.operations import models as m
from config.people.models import Capability, Membership, PortalApplication, ProgramReference, WorkspaceGrant

random.seed(4)
User = get_user_model()
now = timezone.now()


def person(first, last, role=Role.MEMBER, password=None):
    email = f"{first.lower()}.{last.lower()}@example.com"
    user = User.objects.create_user(username=email, email=email, password=password or "unused-password-123", first_name=first, last_name=last)
    identity = EmailIdentity.objects.create(user=user, email=email)
    return RoleAssignment.objects.create(identity=identity, role=role, scope=Scope.ECOSYSTEM, is_default=True)


manager = person("Preview", "Manager", Role.MANAGEMENT, password="staging-preview-only")
for capability in Capability.values:
    WorkspaceGrant.objects.create(workspace=manager, capability=capability)
mentor = person("Ibrahim", "Musa", Role.AMBASSADOR)
staff2 = person("Grace", "Okafor", Role.MANAGEMENT)

firsts = ["Amina", "Musa", "Fatima", "Yusuf", "Hauwa", "Sani", "Zainab", "Bello", "Aisha", "Umar", "Halima", "Aliyu", "Maryam", "Idris",
          "Khadija", "Abdullahi", "Safiya", "Usman", "Rukayya", "Nasir", "Jamila", "Shehu", "Hadiza", "Kabiru", "Binta", "Tijjani"]
lasts = ["Yusuf", "Abubakar", "Bello", "Ibrahim", "Sani", "Garba", "Lawal", "Danjuma", "Aliyu", "Haruna", "Usman", "Tanko", "Shuaibu"]
members = [person(first, lasts[i % len(lasts)]) for i, first in enumerate(firsts)]
Membership.objects.filter(identity=members[-1].identity).update(status="inactive")
Membership.objects.filter(identity=members[-2].identity).update(status="on_hold")

program = ProgramReference.objects.create(scope=Scope.ECOSYSTEM, name="Software Development")
design = ProgramReference.objects.create(scope=Scope.ECOSYSTEM, name="Product Design")
Membership.objects.filter(identity__in=[r.identity for r in members[:24]]).update(program=program)
version = m.ProgramVersion.objects.create(program=program, number=1, objectives="Build and ship software.", active=True)
frontend = m.Track.objects.create(version=version, name="Frontend")
backend = m.Track.objects.create(version=version, name="Backend")
cohort = m.Cohort.objects.create(scope=Scope.ECOSYSTEM, created_by=manager, title="Cohort A", version=version, starts=now.date() - timedelta(days=40),
                                 ends=now.date() + timedelta(days=80), capacity=30, status="active")
cohort_b = m.Cohort.objects.create(scope=Scope.ECOSYSTEM, created_by=manager, title="Cohort B", version=version, starts=now.date() + timedelta(days=20),
                                   ends=now.date() + timedelta(days=140), capacity=30, status="planned")
enrolments = []
for index, role in enumerate(members[:24]):
    member = Membership.objects.get(identity=role.identity, scope=Scope.ECOSYSTEM)
    enrolments.append(m.Enrollment.objects.create(cohort=cohort, member=member, track=frontend if index % 2 else backend))

due = (timezone.localtime(now) + timedelta(days=25)).replace(hour=17, minute=0, second=0, microsecond=0)
for index, role in enumerate(members[:24]):
    status = m.Task.Status.SUBMITTED if index >= 8 else m.Task.Status.ASSIGNED
    m.Task.objects.create(scope=Scope.ECOSYSTEM, created_by=manager, title="Build a sign-up page", assignee=role, due=due, status=status,
                          cohort=cohort, enrollment=enrolments[index], assigned=now, assigned_by=manager, instructions="Build a sign-up page with validation.")
for index, role in enumerate(members[:24]):
    m.Task.objects.create(scope=Scope.ECOSYSTEM, created_by=manager, title="Write a project proposal", assignee=role, due=due + timedelta(days=14),
                          status=m.Task.Status.ASSIGNED if index % 3 else m.Task.Status.APPROVED, cohort=cohort, enrollment=enrolments[index])

meeting = m.Meeting.objects.create(scope=Scope.ECOSYSTEM, created_by=manager, title="Project review meeting", purpose="Review projects.",
                                   starts=due - timedelta(days=3, hours=1), ends=due - timedelta(days=3) + timedelta(hours=1),
                                   location="Training Room 2", online_url="https://meet.example.com/diginorth-review", format="hybrid")
for index, role in enumerate(members[:12]):
    m.Registration.objects.create(meeting=meeting, participant=role, response=["accepted", "pending", "declined"][index % 3])

stage = m.ProjectStage.objects.create(scope=Scope.ECOSYSTEM, name="Prototype", position=1)
project = m.Project.objects.create(scope=Scope.ECOSYSTEM, created_by=manager, title="Kaduna Market App", objectives="Help traders sell online.",
                                   stage=stage, lead=members[0], mentor=mentor)
for role in members[1:5]:
    m.ProjectMember.objects.create(project=project, participant=role, responsibility="Developer")

m.Publication.objects.create(scope=Scope.ECOSYSTEM, created_by=manager, title="Demo day is on 30 January", kind="announcement",
                             body="Every cohort will show what they built. Families and partners are welcome. Bring your laptop and a friend.",
                             audience="all", published=now)

statuses = ["Submitted", "Under Review", "Shortlisted", "Invited", "Waitlisted", "Declined"]
for index, name in enumerate(["Abdul Rahman", "Chidinma Eze", "Precious Danladi", "Samuel Ayuba", "Nafisa Kabir", "Tobi Adeyemi", "Ruth Gyang"]):
    PortalApplication.objects.create(full_name=name, email=f"{name.split()[0].lower()}@applicant.example.com", phone=f"0803000{index:04d}",
                                     interests=["software"], status=statuses[index % len(statuses)])

m.MailContact.objects.create(name="Kaduna Learning Hub", email="hub@partner.example.com")
m.MailContact.objects.create(name="Arewa Tech Foundation", email="hello@arewatech.example.com")
for index, (sender, subject, body) in enumerate([
    ("hub@partner.example.com", "Room booking for Saturday", "Hello,\n\nThe main hall is free on Saturday from 10 am. Shall we hold it for the demo rehearsal?\n\nThanks,\nKaduna Learning Hub"),
    ("hello@arewatech.example.com", "Sponsorship for demo day", "Dear DigiNorth team,\n\nWe would like to sponsor lunch on demo day. Who should we speak to?\n\nBest,\nArewa Tech"),
    ("amina.yusuf@example.com", "Question about the sign-up task", "Hi,\n\nShould the sign-up page also have a password reset link?\n\nAmina"),
]):
    mail = m.SharedMail.objects.create(key=uuid4(), folder="inbox", address=sender, subject=subject, body=body, recipients=["admin@diginorth.net"], unread=index != 2)
    m.SharedMail.objects.filter(pk=mail.pk).update(created=now - timedelta(hours=5 * index + 1))
print("Seeded. Sign in as member.one@example.com / Mail-preview-2026")
