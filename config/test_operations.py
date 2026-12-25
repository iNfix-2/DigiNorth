from datetime import timedelta
import base64
import hashlib
import hmac
import json
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from config.accounts.models import EmailIdentity, Role, RoleAssignment, Scope
from config.operations import models as m, policies as p, services as s
from config.people.models import (
    Application, ApplicationStatus, AuditEvent as PeopleAuditEvent, Invitation, Membership, Profile, ProgramReference, WorkspaceGrant,
)
from config.operations.analytics import snapshot


def actor(name, role, scope=Scope.ACADEMY):
    user = get_user_model().objects.create(username=name, first_name=name.title())
    identity = EmailIdentity.objects.create(user=user, email=f"{name}@example.test")
    return RoleAssignment.objects.create(identity=identity, role=role, scope=scope, is_default=True)


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class OperationalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.manager = actor("manager", Role.MANAGEMENT)
        cls.unprivileged = actor("lead", Role.MANAGEMENT)
        cls.member = actor("member", Role.MEMBER)
        cls.other = actor("other", Role.MEMBER)
        cls.ambassador = actor("ambassador", Role.AMBASSADOR)
        cls.external = actor("external", Role.MANAGEMENT, Scope.ECOSYSTEM)
        cls.membership = Membership.objects.get(identity=cls.member.identity, scope=Scope.ACADEMY)
        for capability in p.GRANTS.values():
            WorkspaceGrant.objects.create(workspace=cls.manager, capability=capability)
        cls.now = timezone.now()
        cls.base = {"scope": Scope.ACADEMY, "created_by": cls.manager}

    def use(self, workspace):
        self.client.force_login(workspace.identity.user)

    def send(self, kind, op, pk=0, **data):
        if kind == "task" and op == "review":
            data.setdefault("version", m.Submission.objects.filter(task_id=pk).order_by("-version").values_list("version", flat=True).first())
        return self.client.post(reverse("operations:action", args=[kind, op, pk]), {"token": uuid4(), **data})

    def create_task(self, **fields):
        return m.Task.objects.create(**self.base, title="Prototype", instructions="Explain decisions", deliverable="Notes",
                                     due=self.now - timedelta(days=1), assignee=self.member, reviewer=self.manager, **fields)

    def test_all_eighteen_primary_screens_and_unauthenticated_access(self):
        self.assertEqual(self.client.get("/work/").status_code, 302)
        for workspace in (self.member, self.ambassador, self.manager):
            with self.subTest(role=workspace.role):
                self.use(workspace)
                for module, title in p.MODULES.items():
                    if workspace.role == Role.MEMBER:
                        title = {"work": "My work", "programs": "My programs"}.get(module, title)
                    response = self.client.get(f"/{module}/")
                    self.assertContains(response, f"<h1>{title}</h1>")
                    self.assertEqual(response.context["workspace"], workspace)

    def test_task_submission_revisions_approval_and_private_attachment(self):
        from django.conf import settings
        storages = {**settings.STORAGES, "work_private": {
            "BACKEND": "django.core.files.storage.InMemoryStorage",
        }}
        self.enterContext(override_settings(STORAGES=storages))
        self.use(self.manager)
        response = self.send("task", "create", title="Write a report", instructions="Explain the result",
                             deliverable="Short report", due=(self.now - timedelta(days=1)).isoformat(),
                             assignee=self.member.pk, reviewer=self.manager.pk, status="assigned", priority="normal")
        self.assertEqual(response.status_code, 302)
        task = m.Task.objects.get()
        self.assertTrue(task.overdue)
        self.use(self.member)
        url = reverse("operations:action", args=["task", "submit", task.pk])
        token = uuid4()
        self.assertEqual(self.client.post(url, {"token": token, "notes": "Version one", "evidence": SimpleUploadedFile("notes.txt", b"Private notes")}).status_code, 302)
        self.assertEqual(self.client.post(url, {"token": token, "notes": "Version one"}).status_code, 302)
        self.assertEqual(task.submissions.count(), 1)
        self.assertEqual(self.send("task", "review", task.pk, status="approved", feedback="Done").status_code, 403)
        evidence = m.Evidence.objects.get()
        self.assertEqual(b"".join(self.client.get(f"/evidence/{evidence.pk}/").streaming_content), b"Private notes")
        self.use(self.other)
        self.assertEqual(self.client.get(f"/evidence/{evidence.pk}/").status_code, 404)
        self.assertEqual(self.client.get(f"/record/task/{task.pk}/").status_code, 404)
        self.use(self.manager)
        self.assertEqual(self.send("task", "review", task.pk, status="revision", feedback="Explain the alternatives").status_code, 302)
        self.use(self.member)
        self.assertEqual(self.send("task", "submit", task.pk, notes="Version two").status_code, 302)
        self.use(self.manager)
        self.assertEqual(self.send("task", "review", task.pk, status="approved", feedback="Meets requirements").status_code, 302)
        task.refresh_from_db()
        self.assertFalse(task.overdue)
        self.assertEqual(list(task.submissions.order_by("version").values_list("version", flat=True)), [1, 2])

    def test_managed_work_progress_blocker_permissions_and_filters(self):
        task = self.create_task()
        self.use(self.unprivileged)
        self.assertEqual(self.client.get(f"/record/task/{task.pk}/").status_code, 404)
        self.use(self.external)
        self.assertEqual(self.client.get(f"/record/task/{task.pk}/").status_code, 404)
        self.use(self.member)
        self.assertEqual(self.send("task", "start", task.pk).status_code, 302)
        self.assertContains(self.send("task", "progress", task.pk, progress=101), "less than or equal to 100")
        self.assertEqual(self.send("task", "progress", task.pk, progress=100, reason="Draft ready").status_code, 302)
        task.refresh_from_db()
        self.assertEqual((task.status, task.progress), ("progress", 100))
        self.assertEqual(self.send("task", "blocker", task.pk, title="Equipment unavailable", reason="Waiting",
                                   impact="Cannot run tests").status_code, 302)
        self.assertContains(self.send("task", "submit", task.pk, notes="Results", evidence=SimpleUploadedFile(
            "fake.png", b"MZ executable")), "Choose a valid")
        self.assertFalse(task.submissions.exists())
        self.use(self.manager)
        blocker = task.blockers.get()
        self.assertEqual(self.send("task", "resolve", task.pk, owner=self.manager.pk, blocker=blocker.pk,
                                   reason="Equipment released").status_code, 302)
        self.assertEqual(self.send("task", "deadline", task.pk, due=(self.now + timedelta(days=4)).isoformat(),
                                   reason="Additional test time").status_code, 302)
        task.refresh_from_db()
        self.assertEqual(task.deadline_condition, "Upcoming")
        self.assertContains(self.client.get("/work/", {"q": task.reference, "priority": "normal"}), task.title)
        self.assertEqual(self.client.get("/work/", {"q": task.reference, "priority": "urgent"}).context["rows"], [])
        self.assertTrue(PeopleAuditEvent.objects.filter(action="ops_task_progress", target=task.pk,
                                                        previous__progress=0, current__progress=100).exists())
        self.assertTrue(m.Notice.objects.filter(workspace=self.member, event_key=f"blocker:{blocker.pk}:resolved").exists())

    def test_ambassador_report_and_review_version(self):
        self.use(self.manager)
        response = self.send("task", "create", title="Community report", instructions="Summarise outreach",
                             deliverable="Report", due=(self.now + timedelta(days=5)).isoformat(),
                             assignee=self.ambassador.pk, reviewer=self.manager.pk, status="assigned", priority="high", report="on")
        self.assertEqual(response.status_code, 302)
        task = m.Task.objects.get()
        self.use(self.ambassador)
        self.assertContains(self.client.get("/work/?tab=reports"), task.title)
        self.assertEqual(self.send("task", "submit", task.pk, title="December outreach", notes="Met participants",
                                   period_start="2026-12-01", period_end="2026-12-02", achievements="Introductions").status_code, 302)
        self.use(self.manager)
        self.assertContains(self.send("task", "review", task.pk, version=9, status="approved", feedback="Reviewed"),
                            "review transition is unavailable")
        self.assertEqual(self.send("task", "review", task.pk, status="approved", feedback="Reviewed").status_code, 302)
        task.refresh_from_db()
        self.assertEqual(task.submissions.get().status, "approved")
        self.assertIsNotNone(task.completed)
        self.assertEqual(task.deadline_condition, "Completed on time")
        self.assertEqual(task.submissions.get().reviews.count(), 1)

    def test_regular_task_report_flag_is_strict_and_report_assignees_are_ambassadors(self):
        self.use(self.manager)
        regular = self.send("task", "create", title="Member task", instructions="Instructions",
                            deliverable="Deliverable", due=(self.now + timedelta(days=2)).isoformat(),
                            assignee=self.member.pk, reviewer=self.manager.pk, status="assigned", priority="normal",
                            report="false")
        self.assertEqual(regular.status_code, 302)
        task = m.Task.objects.get(title="Member task")
        self.assertFalse(task.report)

        invalid = self.send("task", "create", title="Invalid report", instructions="Instructions",
                            deliverable="Deliverable", due=(self.now + timedelta(days=2)).isoformat(),
                            assignee=self.member.pk, reviewer=self.manager.pk, status="assigned", priority="normal",
                            report="on")
        self.assertEqual(invalid.status_code, 200)
        self.assertContains(invalid, "Select a valid choice. That choice is not one of the available choices.")

        report = self.send("task", "create", title="Ambassador report", instructions="Instructions",
                           deliverable="Report", due=(self.now + timedelta(days=2)).isoformat(),
                           assignee=self.ambassador.pk, reviewer=self.manager.pk, status="assigned", priority="normal",
                           report="on")
        self.assertEqual(report.status_code, 302)
        self.assertTrue(m.Task.objects.get(title="Ambassador report").report)

    def test_notification_preferences_outbox_and_scoped_mark_all_read(self):
        self.use(self.manager)
        self.assertEqual(self.client.post("/notifications/read-all/").status_code, 302)
        task = self.create_task()
        notice = m.Notice.objects.create(workspace=self.member, module="work", kind="task", target=task.pk, event_key="test:notice", title="Task update")
        m.NotificationPreference.objects.create(workspace=self.member, category="work", channel="email", enabled=True)
        self.assertEqual(s.inform(self.member, "task", task.pk, "test:notice:2", "Task update"), None)
        self.assertEqual(m.NotificationEmail.objects.filter(recipient=self.member).count(), 1)
        self.assertEqual(self.client.post("/notifications/read-all/").status_code, 302)
        notice.refresh_from_db()
        self.assertIsNone(notice.read)
        self.use(self.member)
        self.assertEqual(self.client.post("/notifications/read-all/").status_code, 302)
        notice.refresh_from_db()
        self.assertIsNotNone(notice.read)

    def test_analytics_snapshot_is_scoped_and_database_derived(self):
        task = self.create_task(status=m.Task.Status.PROGRESS)
        metrics = snapshot(self.manager)
        self.assertEqual(metrics["tasks"], 1)
        self.assertEqual(metrics["in_progress"], 1)
        self.assertEqual(snapshot(self.external)["tasks"], 0)

    @override_settings(RESEND_WEBHOOK_SECRET="whsec_" + base64.b64encode(b"phase12-secret").decode().rstrip("="))
    def test_resend_webhook_signature_replay_and_delivery_state(self):
        invitation = Invitation.objects.create(first_name="Ada", email="ada@example.test", scope=Scope.ACADEMY,
            invited_by=self.manager, status=Invitation.Status.OUTSTANDING, email_status=Invitation.EmailStatus.SENT,
            provider_email_id="provider-1")
        payload = {"type": "email.delivered", "data": {"email_id": "provider-1"}}
        body = json.dumps(payload).encode()
        webhook_id, timestamp = "evt-1", "1733356800"
        secret = base64.b64encode(b"phase12-secret").decode()
        signature = base64.b64encode(hmac.new(b"phase12-secret", f"{webhook_id}.{timestamp}.".encode() + body, hashlib.sha256).digest()).decode()
        response = self.client.post("/webhooks/resend/", body, content_type="application/json",
            HTTP_SVIX_ID=webhook_id, HTTP_SVIX_TIMESTAMP=timestamp, HTTP_SVIX_SIGNATURE=f"v1,{signature}")
        self.assertEqual(response.status_code, 200)
        invitation.refresh_from_db()
        self.assertEqual(invitation.email_status, Invitation.EmailStatus.DELIVERED)
        self.assertEqual(self.client.post("/webhooks/resend/", body, content_type="application/json",
            HTTP_SVIX_ID=webhook_id, HTTP_SVIX_TIMESTAMP=timestamp, HTTP_SVIX_SIGNATURE=f"v1,{signature}").status_code, 200)
        self.assertEqual(self.client.post("/webhooks/resend/", body, content_type="application/json").status_code, 400)
        self.assertEqual(self.client.post("/webhooks/resend/", body, content_type="text/plain",
            HTTP_SVIX_ID=webhook_id, HTTP_SVIX_TIMESTAMP=timestamp, HTTP_SVIX_SIGNATURE=f"v1,{signature}").status_code, 415)

    def test_health_probe_is_minimal_and_not_cached(self):
        response = self.client.get("/healthz/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"ok")
        self.assertEqual(response["Cache-Control"], "no-store")

    def test_meeting_attendance_confidential_decision_and_work_origin(self):
        self.use(self.manager)
        response = self.send("meeting", "create", title="Design review", purpose="Review designs",
                             starts=(self.now - timedelta(hours=3)).isoformat(), ends=(self.now - timedelta(hours=2)).isoformat(),
                             audience="invited", agenda="Review work", minutes="Private senior notes")
        self.assertEqual(response.status_code, 302)
        meeting = m.Meeting.objects.get()
        self.assertEqual(self.send("meeting", "invite", meeting.pk, participant=self.member.pk, expected="on").status_code, 302)
        entry = meeting.registrations.get()
        for _ in range(2):
            self.assertEqual(self.send("meeting", "attendance", meeting.pk, **{f"present_{entry.pk}": "yes"}).status_code, 302)
        self.assertEqual(m.Attendance.objects.count(), 1)
        self.assertEqual(self.send("meeting", "decision", meeting.pk, text="Private planning details").status_code, 302)
        decision = meeting.decisions.get()
        self.assertEqual(self.send("meeting", "action-task", meeting.pk, decision=decision.pk, title="Record design decisions",
                                   instructions="Document the agreed design", deliverable="Notes", priority="normal",
                                   assignee=self.member.pk, reviewer=self.manager.pk, due=(self.now + timedelta(days=1)).isoformat()).status_code, 302)
        self.assertEqual(decision.task.meeting, meeting)
        self.use(self.member)
        response = self.client.get(f"/record/meeting/{meeting.pk}/")
        self.assertContains(response, "Record design decisions")
        self.assertNotContains(response, "Private senior notes")
        self.assertNotContains(response, "Private planning details")
        self.use(self.ambassador)
        self.assertEqual(self.client.get(f"/record/meeting/{meeting.pk}/").status_code, 404)

    def test_everyone_can_be_invited_and_marked_in_one_go(self):
        self.use(self.manager)
        meeting = m.Meeting.objects.create(**self.base, title="Robotics club", purpose="Build", audience="invited",
                                           starts=self.now - timedelta(hours=2), ends=self.now - timedelta(hours=1))
        self.assertEqual(self.send("meeting", "invite", meeting.pk, participant=[self.member.pk, self.other.pk], expected="on").status_code, 302)
        here, away = (meeting.registrations.get(participant=person) for person in (self.member, self.other))
        self.assertContains(self.send("meeting", "attendance", meeting.pk), "Mark at least one person as present or absent.")
        marks = {f"present_{here.pk}": "yes", f"present_{away.pk}": "no"}
        self.assertEqual(self.send("meeting", "attendance", meeting.pk, **marks).status_code, 302)
        self.assertEqual(dict(m.Attendance.objects.values_list("registration", "present")), {here.pk: True, away.pk: False})

    def test_cohorts_and_projects_can_be_edited(self):
        self.use(self.manager)
        version = m.ProgramVersion.objects.create(program=ProgramReference.objects.create(scope=Scope.ACADEMY, name="Academy", academy=True),
                                                  objectives="Build", active=True)
        stage = m.ProjectStage.objects.create(scope=Scope.ACADEMY, name="Prototype", position=1)
        cohort = m.Cohort.objects.create(**self.base, title="Cohort A", version=version, starts=self.now.date(),
                                         ends=(self.now + timedelta(days=10)).date(), capacity=5)
        project = m.Project.objects.create(**self.base, title="Drone", objectives="Map farms", stage=stage, lead=self.manager)
        for kind, row in (("cohort", cohort), ("project", project)):
            page = self.client.get(reverse("operations:action", args=[kind, "edit", row.pk]))
            self.assertEqual(page.status_code, 200)
            form = page.context["form"]
            values = {field.html_name: field.value() for field in form if field.value() not in (None, "", [])}
            self.assertNotIn({"cohort": "version", "project": "stage"}[kind], form.fields)
            response = self.client.post(page.request["PATH_INFO"], {**values, "title": "New name"})
            self.assertEqual(response.status_code, 302, response.context and response.context["form"].errors)
            row.refresh_from_db()
            self.assertEqual(row.title, "New name")

    def test_meeting_calendar_opens_one_day(self):
        self.use(self.manager)
        day = timezone.localtime(self.now).replace(hour=12, minute=0, second=0, microsecond=0) + timedelta(days=2)
        for title, starts in (("Drone practice", day), ("Open day", day + timedelta(days=1))):
            m.Meeting.objects.create(**self.base, title=title, purpose="Practice", audience="scope", starts=starts, ends=starts + timedelta(hours=1))
        response = self.client.get("/meetings/", {"tab": "all", "month": f"{day:%Y-%m}", "day": f"{day:%Y-%m-%d}"})
        self.assertEqual([row["title"] for row in response.context["rows"]], ["Drone practice"])
        self.assertEqual(self.client.get("/meetings/?tab=all&day=not-a-day").status_code, 200)

    def test_upcoming_meetings_are_counted_whatever_the_report_period(self):
        for days in (3, 40):
            starts = self.now + timedelta(days=days)
            m.Meeting.objects.create(**self.base, title=f"In {days} days", purpose="Plan", audience="scope", starts=starts, ends=starts + timedelta(hours=1))
        self.use(self.manager)
        for period in (7, 30):
            numbers = {label: value for label, value, *_ in self.client.get(f"/insights/?period={period}").context["metrics"]}
            self.assertEqual(numbers["Upcoming meetings"], 2)

    def test_idea_is_kept_as_a_draft_until_it_is_submitted(self):
        self.use(self.member)
        idea = {"title": "Solar dryer", "problem": "Grain spoils", "solution": "Dry it with the sun"}
        self.assertEqual(self.send("idea", "create", **idea).status_code, 302)
        self.assertEqual(m.Idea.objects.get().status, "draft")
        self.assertEqual(self.send("idea", "create", **{**idea, "title": "Water sensor"}, submit="on").status_code, 302)
        self.assertEqual(m.Idea.objects.get(title="Water sensor").status, "submitted")

    def test_project_is_counted_once_however_many_people_are_in_its_team(self):
        for position, name in enumerate(("Design", "Build"), 1):
            stage = m.ProjectStage.objects.create(scope=Scope.ACADEMY, position=position, name=name)
            project = m.Project.objects.create(**self.base, title=f"{name} project", objectives="Improve it", stage=stage, lead=self.member)
            for person in (self.other, self.ambassador, self.unprivileged):
                m.ProjectMember.objects.create(project=project, participant=person, responsibility="Support")
        m.Milestone.objects.create(project=project, title="First version", description="Build it", owner=self.member,
                                   due=self.now - timedelta(days=1), deliverable="A prototype")
        self.use(self.member)
        response = self.client.get("/innovation/")
        self.assertEqual(response.context["side"]["bars"], [("Design", 1), ("Build", 1)])
        self.assertContains(response, "First version")
        self.assertContains(response, "Was due yesterday")

    def test_enrollment_is_named_by_program_for_the_member_and_by_person_for_staff(self):
        reference = ProgramReference.objects.create(scope=Scope.ACADEMY, name="Robotics basics")
        version = m.ProgramVersion.objects.create(program=reference, objectives="Build a prototype", active=True)
        cohort = m.Cohort.objects.create(**self.base, title="Cohort A", version=version,
                                         starts=self.now.date(), ends=(self.now + timedelta(days=10)).date(), capacity=5)
        enrollment = m.Enrollment.objects.create(cohort=cohort, member=self.membership)
        for workspace, title in ((self.member, "Robotics basics"), (self.manager, "Member")):
            with self.subTest(role=workspace.role):
                self.use(workspace)
                row = self.client.get("/programs/?tab=enrollment").context["rows"][0]
                self.assertEqual((row["title"], row["facts"]), (title, [("layers", "Cohort A")]))
                self.assertContains(self.client.get(f"/record/enrollment/{enrollment.pk}/"), f"{title}</h1>")

    def test_members_already_in_a_cohort_of_the_program_are_not_offered_to_apply(self):
        reference = ProgramReference.objects.create(scope=Scope.ACADEMY, name="Foundations")
        version = m.ProgramVersion.objects.create(program=reference, objectives="Learn by building.", active=True)
        cohort = m.Cohort.objects.create(**self.base, title="Foundations cohort", version=version,
                                         starts=self.now.date(), ends=(self.now + timedelta(days=10)).date(), capacity=5)
        m.Enrollment.objects.create(cohort=cohort, member=self.membership)
        Profile.objects.create(identity=self.member.identity, location="Kano", interests="Technology", education="BSc")
        self.member.identity.user.last_name = "Fixture"
        self.member.identity.user.save(update_fields=["last_name"])
        self.use(self.member)
        page = self.client.get(f"/record/catalog/{version.pk}/")
        self.assertContains(page, "You&#x27;re enrolled")
        self.assertContains(page, "Foundations cohort")
        self.assertNotContains(page, "Apply for program")
        self.assertContains(self.send("catalog", "apply", version.pk, statement=""), "already enrolled in this program")
        self.assertFalse(Application.objects.filter(applicant=self.member.identity).exists())

    def test_history_names_every_change_in_plain_words(self):
        from config.operations.wording import FORMS, change_name
        for kind, op in FORMS:
            name = change_name(f"ops_{kind}_{op}")
            self.assertNotRegex(name, r"[_.]|^(Add|New|Edit|Change|Create|Share|Revise) ", f"{kind} {op}")
        self.assertEqual([change_name(name) for name in ("ops_task_edit", "follow-new", "something_new")],
                         ["Task edited", "Follow-up planned", "Something new"])

    def test_approved_work_enables_human_progression(self):
        reference = ProgramReference.objects.create(scope=Scope.ACADEMY, name="Academy", academy=True)
        version = m.ProgramVersion.objects.create(program=reference, objectives="Build a prototype", active=True)
        phase = m.Phase.objects.create(version=version, name="Foundations", position=1)
        requirement = m.PhaseRequirement.objects.create(phase=phase, title="Prototype", instructions="Document prototype")
        cohort = m.Cohort.objects.create(**self.base, title="Cohort A", version=version,
                                         starts=self.now.date(), ends=(self.now + timedelta(days=10)).date(), capacity=5)
        application = Application.objects.create(applicant=self.member.identity, program=reference, status=ApplicationStatus.ACCEPTED)
        self.use(self.manager)
        self.assertEqual(self.send("cohort", "enroll", cohort.pk, member=self.membership.pk, application=application.pk).status_code, 302)
        enrollment = cohort.enrollments.get()
        task = self.create_task(cohort=cohort, enrollment=enrollment, requirement=requirement, status=m.Task.Status.SUBMITTED)
        m.Submission.objects.create(task=task, version=1, notes="Evidence", author=self.member)
        self.assertContains(self.send("enrollment", "progress", enrollment.pk, approved="yes", reason="Check"), "requires all configured evidence")
        self.assertEqual(self.send("task", "review", task.pk, status="approved", feedback="Reviewed").status_code, 302)
        self.assertEqual(self.send("enrollment", "progress", enrollment.pk, approved="yes", reason="All evidence complete").status_code, 302)
        enrollment.refresh_from_db()
        self.assertIsNotNone(enrollment.completed)
        self.use(self.other)
        self.assertEqual(self.client.get(f"/record/enrollment/{enrollment.pk}/").status_code, 404)

    def test_idea_review_conversion_and_scoped_projects(self):
        self.use(self.member)
        self.assertEqual(self.send("idea", "create", title="Campus map", problem="Hard to find resources",
                                   solution="Create a campus guide", submit="on").status_code, 302)
        idea = m.Idea.objects.get()
        self.use(self.manager)
        for decision in ("review", "approved"):
            self.assertEqual(self.send("idea", "evaluate", idea.pk, decision=decision, criteria="Fit", notes="Reviewed").status_code, 302)
        stage = m.ProjectStage.objects.create(scope=Scope.ACADEMY, name="Prototype", position=1)
        token = uuid4()
        path = reverse("operations:action", args=["idea", "convert", idea.pk])
        for _ in range(2):
            self.assertEqual(self.client.post(path, {"token": token, "lead": self.member.pk, "stage": stage.pk}).status_code, 302)
        project = m.Project.objects.get()
        self.assertEqual(project.idea, idea)
        self.use(self.member)
        self.assertContains(self.client.get(f"/record/project/{project.pk}/"), "Campus map")
        self.use(self.external)
        self.assertEqual(self.client.get(f"/record/project/{project.pk}/").status_code, 404)

    def test_campaign_reports_publication_filters_exports_and_search(self):
        self.use(self.manager)
        self.assertEqual(self.send("campaign", "create", title="Campus outreach", objectives="Reach learners",
                                   audience="Students", starts=self.now.date(), ends=self.now.date(), status="active",
                                   ambassadors=[self.ambassador.pk]).status_code, 302)
        campaign = m.Campaign.objects.get()
        m.Publication.objects.create(**self.base, title="Private brief", audience="management", body="Scope only",
                                     kind=m.Publication.Kind.ANNOUNCEMENT, published=self.now - timedelta(days=1))
        self.use(self.ambassador)
        self.assertEqual(self.send("campaign", "outreach", campaign.pk, title="Workshop", occurred=self.now.isoformat(),
                                   notes="Demonstration", engagements=12).status_code, 302)
        self.assertEqual(self.client.get("/insights/?export=csv").status_code, 403)
        self.assertNotContains(self.client.get("/search/?q=Private"), "Private brief")
        self.use(self.manager)
        activity = m.Outreach.objects.get()
        self.assertEqual(self.send("campaign", "verify", campaign.pk, activity=activity.pk, reason="Verified").status_code, 302)
        self.assertContains(self.client.get("/community/"), "Verified engagement")
        self.assertContains(self.client.get("/insights/?period=7&export=csv"), "Approved required work")
        self.use(self.external)
        self.assertEqual(self.client.get(f"/record/campaign/{campaign.pk}/").status_code, 404)
        self.use(self.unprivileged)
        self.assertEqual(self.client.get("/insights/?export=csv").status_code, 403)
        self.assertEqual(self.send("publication", "create", title="Blocked").status_code, 403)



    def test_team_task_metadata_does_not_grant_submission_access(self):
        stage = m.ProjectStage.objects.create(scope=Scope.ACADEMY, position=1, name="Prototype")
        project = m.Project.objects.create(
            **self.base, title="Shared project", objectives="Improve the prototype", stage=stage, lead=self.member,
        )
        m.ProjectMember.objects.create(project=project, participant=self.ambassador, responsibility="Support")
        task = self.create_task(project=project, team_visible=True, status=m.Task.Status.SUBMITTED)
        submission = m.Submission.objects.create(task=task, author=self.member, notes="Private iteration notes", version=1)
        evidence = m.Evidence.objects.create(submission=submission, filename="notes.txt", data=b"Private")
        self.use(self.ambassador)
        response = self.client.get(f"/record/task/{task.pk}/")
        self.assertContains(response, task.instructions)
        self.assertNotContains(response, submission.notes)
        self.assertEqual(self.client.get(f"/evidence/{evidence.pk}/").status_code, 404)
        self.assertEqual(self.send("task", "submit", task.pk, notes="Tampered").status_code, 403)
        self.assertContains(self.client.get("/work/?tab=team"), "Prototype")

    def test_coordination_evidence_and_scoped_notification(self):
        meeting = m.Meeting.objects.create(
            **self.base, title="Scope check-in", purpose="Coordinate attendance", audience=m.Meeting.Audience.SCOPE,
            starts=self.now + timedelta(days=1), ends=self.now + timedelta(days=1, hours=1),
        )
        meeting.coordinators.add(self.ambassador)
        self.use(self.ambassador)
        response = self.send("meeting", "coordination", meeting.pk, category="escalation", notes="Private coordination concern",
                             evidence=SimpleUploadedFile("notes.txt", b"Private meeting evidence"))
        self.assertEqual(response.status_code, 302)
        evidence = m.Evidence.objects.get()
        notice = m.Notice.objects.get(workspace=self.manager)
        self.assertEqual(self.client.get(f"/evidence/{evidence.pk}/").status_code, 200)
        self.use(self.member)
        self.assertNotContains(self.client.get(f"/record/meeting/{meeting.pk}/"), "Private coordination concern")
        self.assertEqual(self.client.get(f"/evidence/{evidence.pk}/").status_code, 404)
        self.assertEqual(self.client.post(f"/notifications/{notice.pk}/").status_code, 404)
        self.use(self.manager)
        self.assertContains(self.client.get("/notifications/"), "Coordination issue escalated")
        self.assertEqual(self.client.post(f"/notifications/{notice.pk}/").status_code, 302)
        notice.refresh_from_db()
        self.assertIsNotNone(notice.read)


    def test_internal_application_handoff_to_people(self):
        program = ProgramReference.objects.create(scope=Scope.ACADEMY, name="Academy intake", academy=True)
        version = m.ProgramVersion.objects.create(program=program, active=True, objectives="Learn by building.")
        self.use(self.member)
        response = self.send("catalog", "apply", version.pk, statement="I want to learn.")
        self.assertContains(response, "Complete the required People onboarding")
        Profile.objects.create(identity=self.member.identity, location="Kano", interests="Technology", education="BSc")
        self.member.identity.user.last_name = "Fixture"
        self.member.identity.user.save(update_fields=["last_name"])
        self.assertEqual(self.send("catalog", "apply", version.pk, statement="I want to learn.").status_code, 302)
        application = Application.objects.get(applicant=self.member.identity, program=program)
        self.assertEqual(application.status, ApplicationStatus.SUBMITTED)
        self.assertTrue(PeopleAuditEvent.objects.filter(action="application", target=application.pk,
                                                        actor=self.member, current__status=ApplicationStatus.SUBMITTED).exists())
        self.assertContains(self.send("catalog", "apply", version.pk, statement="Another request"), "already on record")
        self.assertEqual(Application.objects.filter(applicant=self.member.identity).count(), 1)
