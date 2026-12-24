"""Staging fixtures for the member design review. SYNTHETIC DATA ONLY, for the package's own SQLite file.

Builds the four Home states from Design_Reference screens 01-04 as four separate accounts, so each can be opened side by
side with the reference:

    amina.returning@example.com   01  Returning member: one of three Week 1 sections drafted
    amina.first@example.com       02  First visit: nothing started, no earlier visit
    amina.changes@example.com     03  Changes requested: reviewer returned Week 1
    amina.used@example.com        04  A project used my idea: AFIT Nest recorded a change from her answer

Everyone else (Tunde Ibrahim, Zainab Musa, Daniel Okafor, Fatima Bello, Ibrahim Aliyu) is a fictional staging person with
an example.com address. Photos are the reference kit's sample portraits, stored as staging-only profile photos.

Run it through staging/reset.sh, which first copies the clean migrated database over dev.sqlite3. The times on the screen
("18m", "1h", "3h") are counted from the moment this runs.
"""
import io
import os
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

PACKAGE = Path("/home/digihosting/Documents/Apzs/Diginorth-member-design")
database = str(settings.DATABASES["default"]["NAME"])
assert database == str(PACKAGE / "dev.sqlite3"), f"Refusing to seed {database}: staging fixtures only go in the package's dev.sqlite3"
assert settings.DATABASES["default"]["ENGINE"].endswith("sqlite3"), "Refusing to seed a non-SQLite database"
assert not os.environ.get("RESEND_API_KEY"), "Refusing to seed with an email key set"

from PIL import Image

from config.accounts.models import EmailIdentity, Role, RoleAssignment, Scope
from config.engage.models import Answer, Challenge, Change, Draft, Opening, Post, Question, Switch, Visit
from config.engage.questions import announce
from config.operations import models as m
from config.people.models import Profile

PHOTOS = PACKAGE / "staging" / "photos"
PASSWORD = os.environ.get("STAGING_PASSWORD", "member-design-review")
LAGOS = ZoneInfo("Africa/Lagos")
now = timezone.now()


def jpeg(name):
    path = PHOTOS / name
    if not path.exists():
        return None
    out = io.BytesIO()
    Image.open(path).convert("RGB").save(out, "JPEG", quality=86)
    return out.getvalue()


def person(username, first, last, role=Role.MEMBER, photo=None, email=None):
    user = get_user_model().objects.create_user(username=username, password=PASSWORD, first_name=first, last_name=last)
    identity = EmailIdentity.objects.create(user=user, email=email or f"{username}@example.com")
    row = RoleAssignment.objects.create(identity=identity, role=role, scope=Scope.ECOSYSTEM, is_default=True)
    profile, _ = Profile.objects.get_or_create(identity=identity)
    if photo:
        profile.photo = jpeg(photo)
    profile.interests = "Product design, housing, attendance"
    profile.save()
    return row


def visit(who, ago, page="dashboard"):
    Visit.objects.create(workspace=who, page=page, path="/dashboard/", started=now - ago, seconds=240)


with transaction.atomic():
    Switch.objects.update_or_create(key="rhythm", defaults={"on": True})
    daniel = person("daniel.okafor", "Daniel", "Okafor", Role.MANAGEMENT, "photo3.webp")
    from config.operations import policies as p
    from config.people.models import Capability, WorkspaceGrant
    for capability in set(Capability.values) | set(p.GRANTS.values()):
        WorkspaceGrant.objects.get_or_create(workspace=daniel, capability=capability)
    tunde = person("tunde.ibrahim", "Tunde", "Ibrahim", photo="photo1.webp")
    zainab = person("zainab.musa", "Zainab", "Musa", photo="photo2.webp")
    fatima = person("fatima.bello", "Fatima", "Bello", photo="photo4.webp")
    ibrahim = person("ibrahim.aliyu", "Ibrahim", "Aliyu", photo="photo5.webp")
    for who, ago in ((tunde, timedelta(minutes=10)), (zainab, timedelta(minutes=40)), (daniel, timedelta(hours=2)), (fatima, timedelta(hours=5)),
                     (ibrahim, timedelta(days=2))):
        visit(who, ago)

    stage = m.ProjectStage.objects.create(scope=Scope.ECOSYSTEM, name="Prototype", position=100)
    nest = m.Project.objects.create(title="AFIT Nest", objectives="Help students find reliable housing close to campus.", stage=stage,
                                    lead=tunde, created_by=daniel, scope=Scope.ECOSYSTEM)
    attend = m.Project.objects.create(title="SmartAttend", objectives="Make attendance easier for students and lecturers.", stage=stage,
                                      lead=zainab, created_by=daniel, scope=Scope.ECOSYSTEM)
    Opening.objects.create(project=nest, looking_for="Help students find reliable housing close to campus.", roles="Product design\nResearch",
                           first_task="Check three listings near the north gate and note what is missing.", opened_by=tunde)
    Opening.objects.create(project=attend, looking_for="Make attendance easier for students and lecturers.", roles="Software development\nTesting",
                           first_task="Try the new attendance screen and say what slowed you down.", opened_by=zainab)

    question = Question.objects.create(project=nest, prompt="What would you check before travelling to view a room?",
                                       detail="We’re testing the details shown on room listings.",
                                       choices="Is the room still available?\nWhat will I pay in total?\nHow far is it from campus?", owner=tunde, created_by=tunde,
                                       status=Question.Status.OPEN, opens=now - timedelta(minutes=18), minutes=1)
    Question.objects.create(project=attend, prompt="Which attendance screen is quicker to use?", owner=zainab, created_by=zainab,
                            status=Question.Status.OPEN, opens=now - timedelta(days=2), minutes=3)
    update = Post.objects.create(author=zainab, project=attend, kind=Post.Kind.SHOWCASE,
                                 body="Help us test a new attendance screen.\nWhat should happen if a phone goes flat during class?")
    Post.objects.filter(pk=update.pk).update(created=now - timedelta(hours=1))
    Challenge.objects.create(title="Introduce yourself and what you want to build.", brief="Two or three sentences in Community.",
                             starts=now - timedelta(hours=3), ends=now + timedelta(days=6), created_by=daniel)

    starts = datetime(2027, 1, 9, 10, 0, tzinfo=LAGOS)
    homebrew = m.Meeting.objects.create(scope=Scope.ECOSYSTEM, created_by=daniel, title="DigiNorth Homebrew",
                                        purpose="Meet the cohort, share an unfinished idea and find a collaborator. Bring one thing you can offer and one thing you need.",
                                        agenda="Welcome and introductions, show and tell, mixed-discipline problem groups and next steps.",
                                        format=m.Meeting.Format.HYBRID, location="Hall A1, AFIT Kaduna", starts=starts,
                                        ends=starts + timedelta(minutes=90), status=m.Meeting.Status.SCHEDULED,
                                        audience=m.Meeting.Audience.SCOPE)
    due = datetime(2027, 1, 15, 17, 0, tzinfo=LAGOS)

    def amina(slug, ago_visit=None):
        row = person(f"amina.{slug}", "Amina", "Yusuf", photo="photo0.webp", email=f"amina.{slug}@example.com")
        Profile.objects.filter(identity=row.identity).update(
            institution="AFIT", location="Kaduna",
            biography="Product design learner at AFIT, Kaduna. I enjoy solving everyday problems for students.")
        task = m.Task.objects.create(scope=Scope.ECOSYSTEM, created_by=daniel, title="Week 1: Problem mapping", assignee=row,
                                     instructions="Choose a community problem and explain who it affects. Add what you can offer, ask for "
                                                  "feedback and decide what you’ll try next.",
                                     reviewer=daniel, due=due, status=m.Task.Status.ASSIGNED)
        m.Registration.objects.create(meeting=homebrew, participant=row)
        if ago_visit:
            visit(row, ago_visit)
        return row, task

    problem = {"who": "First-year students who live off campus.", "why": "They lose marks when the campus bus is late."}
    full = {**problem, "skill": "Talking to people", "learn": "How to build a simple app", "question": "Has anyone timed the buses?",
            "peer": "Fatima said to name the bus route.", "next": "Count late buses for one week."}

    # 01 Returning member: Problem drafted, next is Skills & learning goals.
    returning, task1 = amina("returning", timedelta(days=1))
    Draft.objects.create(task=task1, author=returning, form="week1", step=1, data=problem, version=2)

    # 02 First visit: nothing yet, no earlier visit.
    first, _task2 = amina("first")

    # 03 Changes requested: all three sections, submitted, returned with one request.
    changes, task3 = amina("changes", timedelta(days=1))
    Draft.objects.create(task=task3, author=changes, form="week1", step=2, data=full, version=4, handed_in=1)
    submission = task3.submissions.create(author=changes, version=1, notes="Week 1 draft")
    review = m.WorkReview.objects.create(submission=submission, reviewer=daniel, status=m.Task.Status.REVISION,
                                         feedback="Add one specific example of how the problem affects someone.")
    m.Task.objects.filter(pk=task3.pk).update(status=m.Task.Status.REVISION)
    m.Notice.objects.create(workspace=changes, module="work", kind="task", target=task3.pk, event_key=f"review:{review.pk}",
                            title="Work revision requested", body="", link="")

    # 04 A project used my idea: she answered the AFIT Nest question; the team recorded a change that used it.
    used, task4 = amina("used", timedelta(days=1))
    Draft.objects.create(task=task4, author=used, form="week1", step=1, data=problem, version=2)
    answer = Answer.objects.create(question=question, member=used, choice="Is the room still available?", text="")
    Answer.objects.filter(pk=answer.pk).update(created=now - timedelta(days=1))
    change = Change.objects.create(question=question, author=tunde, kind=Change.Kind.CHANGE,
                                   summary="We added a confirmation date.",
                                   sample="Single room near AFIT\nAvailable · Confirmed today", follow_up="What else should the listing show?")
    change.used.add(answer)
    announce(change, [answer])

# ---- Checkpoint B: the rest of the reference screens ------------------------------------------------------------------
from config.engage.models import Comment, DirectoryChoice, FeedbackRequest, PortfolioEntry

with transaction.atomic():
    # The other teams on the reference catalogue (screen 09). Fictional staging projects, each with a short question.
    for title, goal, role, lead in (("Drone experiments", "Help beginners understand our flight equipment.", "Hardware", ibrahim),
                                    ("Campus chat", "Design a messaging experience for low-data connections.", "Writing", fatima),
                                    ("Traffic-light prototype", "Design a classroom model with a safe pedestrian signal.", "Hardware", ibrahim),
                                    ("AI-operated 3D printer", "Explore everyday objects we could prototype locally.", "Community research", fatima),
                                    ("Quantum Random Number Generator", "Make a student science demo easier for beginners to follow.", "Writing", daniel)):
        team = m.Project.objects.create(title=title, objectives=goal, stage=stage, lead=lead, created_by=daniel, scope=Scope.ECOSYSTEM)
        Opening.objects.create(project=team, looking_for=goal, roles=role, first_task="Read the project notes and suggest one improvement.", opened_by=lead)
        Question.objects.create(project=team, prompt=f"What would make {title} easier to understand for a beginner?", owner=lead,
                                created_by=lead, status=Question.Status.OPEN, opens=now - timedelta(days=3), minutes=3)
    # Tunde's update on AFIT Nest (screen 10) and the community feed (screens 27 and 30). Older than the Home rows, so
    # Checkpoint A's Home states keep the same three activity rows.
    nest_update = Post.objects.create(author=tunde, project=nest, kind=Post.Kind.PROJECT, body="We’re testing the details shown on room listings.")
    asked = Post.objects.create(author=tunde, project=nest, kind=Post.Kind.QUESTION,
                                body="What’s the first thing you’d check before travelling to see a room near campus? We’re working on the AFIT Nest listing screen.")
    fatima_q = Post.objects.create(author=fatima, kind=Post.Kind.QUESTION, body="I’m new to interface design. What’s one question you always ask before sketching a screen?")
    daniel_u = Post.objects.create(author=daniel, kind=Post.Kind.UPDATE,
                                   body="Bring an unfinished idea to Homebrew on Saturday, 9 January. We’ll pair up across tracks and pick a small thing to build together.")
    for post, ago in ((nest_update, timedelta(days=1, hours=2)), (asked, timedelta(hours=4)), (fatima_q, timedelta(days=1, hours=3)), (daniel_u, timedelta(days=1, hours=5))):
        Post.objects.filter(pk=post.pk).update(created=now - ago)

    # The other Amina accounts are the same fictional member in other states: keep them out of each other's directory.
    def state(slug, **extra):
        row, task = amina(slug, timedelta(days=1))
        DirectoryChoice.objects.create(workspace=row, hidden=True)
        return row, task

    for row in RoleAssignment.objects.filter(identity__email__startswith="amina."):
        DirectoryChoice.objects.get_or_create(workspace=row, defaults={"hidden": True})
    reply_on = Comment.objects.create(post=asked, author=returning, body="I would ask for the last date someone confirmed that the room was still available.")
    Comment.objects.filter(pk=reply_on.pk).update(created=now - timedelta(hours=3, minutes=30))

    listing = {"who": "Students looking for a room near AFIT",
               "why": "A room can be taken by the time a student gets there. They waste transport money and miss other appointments."}
    bring = {**listing, "skill": "I can sketch a clearer room listing.", "learn": "I want to learn how to test a design with students.",
             "question": "What would convince you a room is still available?"}
    done = {**bring, "peer": "A student suggested showing the last confirmation date.", "facilitator": "My facilitator suggested a small test with two students.",
            "next": "I will show two students a sample listing and ask if they would travel to see the room."}

    # 20-22 Feedback: the third step, with a request to Zainab that she has answered.
    feedback, task_f = state("feedback")
    draft_f = Draft.objects.create(task=task_f, author=feedback, form="week1", step=2, data=bring, version=3)
    FeedbackRequest.objects.create(draft=draft_f, recipient=zainab, state=FeedbackRequest.State.REPLIED,
                                   extract="A room can be taken by the time a student gets there. They waste transport money and miss other appointments.",
                                   question="What would convince you a room is still available?",
                                   reply="A student suggested showing the last confirmation date.", replied=now - timedelta(hours=2),
                                   history=[{"to": zainab.pk, "at": (now - timedelta(hours=5)).isoformat()}])
    m.Notice.objects.create(workspace=feedback, module="work", kind="task", target=task_f.pk, event_key="engage:feedback-reply:seed",
                            title="Zainab Musa replied to your feedback request", body="A student suggested showing the last confirmation date.",
                            link=f"/dashboard/work/draft/{task_f.pk}/?step=2")
    # 13 Contribution received: she answered SmartAttend's question and the team hasn't replied yet.
    Answer.objects.create(question=Question.objects.get(project=attend), member=feedback, text="Let students report an absence when their phone was offline.")

    # 23 Review before submission: every section written, not yet handed in.
    ready, task_r = state("ready")
    Draft.objects.create(task=task_r, author=ready, form="week1", step=2, data=done, version=5)

    # 24 Submission receipt: handed in, waiting for Daniel's review.
    submitted, task_s = state("submitted")
    from config.engage.drafts import as_submission
    draft_s = Draft.objects.create(task=task_s, author=submitted, form="week1", step=2, data=done, version=5, handed_in=1)
    task_s.submissions.create(author=submitted, version=1, **as_submission(draft_s))
    m.Task.objects.filter(pk=task_s.pk).update(status=m.Task.Status.SUBMITTED)

    # 26 and 35-37 Approved: Daniel approved Week 1; AFIT Nest used her answer and her portfolio has that contribution.
    approved, task_a = state("approved")
    draft_a = Draft.objects.create(task=task_a, author=approved, form="week1", step=2, data=done, version=6, handed_in=2)
    first_try = task_a.submissions.create(author=approved, version=1, **as_submission(draft_a))
    m.WorkReview.objects.create(submission=first_try, reviewer=daniel, status=m.Task.Status.REVISION, feedback="Add one specific example.")
    second = task_a.submissions.create(author=approved, version=2, **as_submission(draft_a))
    m.WorkReview.objects.create(submission=second, reviewer=daniel, status=m.Task.Status.APPROVED, feedback="Daniel verified this work.")
    m.Task.objects.filter(pk=task_a.pk).update(status=m.Task.Status.APPROVED, completed=now - timedelta(hours=6))
    theirs = Answer.objects.create(question=question, member=approved, choice="Is the room still available?",
                                   text="I tested the room listing and suggested that students should see who confirmed availability.")
    change.used.add(theirs)
    PortfolioEntry.objects.create(member=approved, source=PortfolioEntry.Source.ANSWER, source_id=theirs.pk, title="AFIT Nest",
                                  summary="I tested the room listing and suggested that students should see who confirmed availability.",
                                  role="Product feedback", outcome=change.summary, verified=PortfolioEntry.Verified.LEAD, verified_by=tunde)

    # 11 Join request pending: she asked to join AFIT Nest and Tunde hasn't decided yet.
    from config.engage.models import JoinRequest
    JoinRequest.objects.create(project=nest, member=ready, message="I can help review room listings.")
    # 16 SmartAttend example: the team tried her answer and asks a follow-up question.
    tried = Answer.objects.create(question=Question.objects.get(project=attend), member=ready,
                                  text="Let students report an absence when their phone was offline.")
    attend_change = Change.objects.create(question=tried.question, author=zainab, kind=Change.Kind.CHANGE,
                                          summary="We added a way to challenge an absence.",
                                          sample="Attendance record\nAbsent · General Technology Foundations, Week 1",
                                          follow_up="What would help you trust the correction process?")
    attend_change.used.add(tried)
    announce(attend_change, [tried])

    # 15 Feedback shared: the team used her answer and she has replied to their follow-up.
    replied, task_p = state("replied")
    Draft.objects.create(task=task_p, author=replied, form="week1", step=1, data=problem, version=2)
    hers = Answer.objects.create(question=question, member=replied, choice="Is the room still available?", text="")
    change.used.add(hers)
    from config.engage.models import ChangeReply
    ChangeReply.objects.create(change=change, member=replied, body="Who confirmed it")

# ---- 33 My programs: General Technology Foundations, Inaugural cohort, with every Amina enrolled -------------------------
from datetime import date

from config.people.models import Membership, ProgramReference

with transaction.atomic():
    program = ProgramReference.objects.create(scope=Scope.ECOSYSTEM, name="General Technology Foundations")
    version = m.ProgramVersion.objects.create(program=program, number=1, active=True,
                                              objectives="Find a community problem, learn by building and work with a team.")
    cohort = m.Cohort.objects.create(scope=Scope.ECOSYSTEM, created_by=daniel, title="Inaugural cohort", version=version,
                                     starts=date(2027, 1, 9), ends=date(2027, 2, 5), capacity=60, status="active")
    week1 = m.Phase.objects.create(version=version, name="Week 1 · Problem mapping", position=1)
    m.Phase.objects.create(version=version, name="Week 2 · Practical workshops", position=2)
    for row in RoleAssignment.objects.filter(identity__email__startswith="amina.").select_related("identity"):
        membership, _ = Membership.objects.update_or_create(identity=row.identity, scope=Scope.ECOSYSTEM,
                                                           defaults={"program": program, "enrolled": True})
        enrollment = m.Enrollment.objects.create(cohort=cohort, member=membership)
        m.PhaseEnrollment.objects.create(enrollment=enrollment, phase=week1)
        m.Task.objects.filter(assignee=row).update(cohort=cohort)

print("Seeded staging. Sign in at http://127.0.0.1:8110/login/ with any amina.*@example.com address and the staging password.")
for row in RoleAssignment.objects.filter(identity__email__startswith="amina.").select_related("identity"):
    print(" ", row.identity.email)
