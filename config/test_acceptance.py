"""Release checks for the member design (Acceptance_Checklist.csv). Each test names the checklist row it answers.

Rows already answered by earlier tests, and rows that need a person on a real phone or a real inbox, are listed with their
evidence in review/checkpoint-c/acceptance.csv."""
import uuid
from datetime import date, timedelta
from html.parser import HTMLParser

from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from config.accounts.models import Role, RoleAssignment, Scope
from config.engage.models import Opening, Post
from config.operations import models as m, policies as p
from config.people.models import Capability, Membership, ProgramReference, WorkspaceGrant
from config.test_people import workspace

DEMO_TOOLS = ("Prototype guide", "Continue as Amina", "Next visit", "Reset prototype", "Use sample text", "Sign out of demo",
              "inside this prototype", "Preview size", "data-a=", "Desktop</button>", "Mobile</button>", "localStorage")


class Controls(HTMLParser):
    """Collects the problems a screen reader or keyboard user would meet: unlabelled fields, nameless buttons and links,
    pictures without alt text, and a missing or repeated page heading."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.problems, self.labels, self.labelled, self.fields = [], 0, set(), []
        self.headings, self.open, self.svg = 0, [], 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "svg":
            self.svg += 1
        if tag == "label":
            self.labels += 1
            if a.get("for"):
                self.labelled.add(a["for"])
        if tag == "h1":
            self.headings += 1
        if tag == "img" and "alt" not in a:
            self.problems.append(f"picture without alt text: {a.get('src', '')[:60]}")
        if tag in ("input", "textarea", "select") and a.get("type") not in ("hidden", "submit", "button") and "hidden" not in a:
            if not (self.labels or a.get("aria-label") or a.get("aria-labelledby") or a.get("title")):
                self.fields.append((a.get("id"), a.get("name")))
        if tag in ("button", "a") and not a.get("aria-hidden"):
            self.open.append([tag, a.get("aria-label") or a.get("title") or "", a.get("href", "")])

    def handle_endtag(self, tag):
        if tag == "svg":
            self.svg -= 1
        if tag == "label":
            self.labels -= 1
        if tag in ("button", "a") and self.open and self.open[-1][0] == tag:
            name, text, href = self.open.pop()
            if not text.strip():
                self.problems.append(f"{name} with no name: {href[:60]}")

    def handle_data(self, data):
        if self.open and not self.svg:
            for item in self.open:
                item[1] += data

    def result(self):
        for field_id, name in self.fields:
            if field_id not in self.labelled:
                self.problems.append(f"field without a label: {name}")
        if self.headings != 1:
            self.problems.append(f"{self.headings} page headings")
        return self.problems


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class ReleaseAcceptanceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.member = workspace("acceptmember", Role.MEMBER, Scope.ECOSYSTEM)
        cls.lead = workspace("acceptlead", Role.MEMBER, Scope.ECOSYSTEM)
        cls.manager = workspace("acceptmanager", Role.MANAGEMENT, Scope.ECOSYSTEM)
        cls.ambassador = workspace("acceptambassador", Role.AMBASSADOR, Scope.ECOSYSTEM)
        for capability in set(Capability.values) | set(p.GRANTS.values()):
            WorkspaceGrant.objects.get_or_create(workspace=cls.manager, capability=capability)
        cls.stage = m.ProjectStage.objects.create(scope=Scope.ECOSYSTEM, name="Prototype", position=100)
        cls.project = cls.add_project("AFIT Nest")
        cls.task = m.Task.objects.create(scope=Scope.ECOSYSTEM, created_by=cls.manager, title="Week 1: Problem mapping", assignee=cls.member,
                                         reviewer=cls.manager, due=timezone.now() + timedelta(days=20), status=m.Task.Status.ASSIGNED)
        cls.meeting = cls.add_meeting("DigiNorth Homebrew", days=10)
        Post.objects.create(author=cls.lead, body="Help us test a new attendance screen.")

    @classmethod
    def add_project(cls, title):
        project = m.Project.objects.create(title=title, objectives="Help students find housing.", stage=cls.stage, lead=cls.lead,
                                           created_by=cls.manager, scope=Scope.ECOSYSTEM)
        Opening.objects.create(project=project, looking_for="Help students.", roles="Product design", first_task="Check three listings.",
                               opened_by=cls.lead)
        return project

    @classmethod
    def add_meeting(cls, title, days):
        starts = timezone.now() + timedelta(days=days)
        meeting = m.Meeting.objects.create(scope=Scope.ECOSYSTEM, created_by=cls.manager, title=title, purpose="Meet the cohort.",
                                           agenda="Introductions.", format=m.Meeting.Format.HYBRID, location="Hall A1, AFIT Kaduna",
                                           starts=starts, ends=starts + timedelta(minutes=90), status=m.Meeting.Status.SCHEDULED,
                                           audience=m.Meeting.Audience.SCOPE)
        m.Registration.objects.create(meeting=meeting, participant=cls.member)
        return meeting

    def use(self, who):
        self.client.force_login(who.identity.user)

    def pages(self):
        return [reverse("dashboard"), reverse("operations:index", args=["work"]), reverse("operations:index", args=["meetings"]),
                reverse("operations:detail", args=["meeting", self.meeting.pk]), reverse("operations:index", args=["programs"]),
                reverse("operations:inbox"), reverse("operations:account"), reverse("open-projects"),
                reverse("project-page", args=[self.project.pk]), reverse("community-feed"), reverse("members"),
                reverse("member-card", args=[self.lead.pk]), reverse("portfolio"), reverse("member-welcome")]

    # DN-04: every member page can be used with a keyboard and a screen reader, and no demo tool reached production.
    def test_dn04_member_pages_have_labels_names_alt_text_one_heading_and_no_demo_tools(self):
        self.use(self.member)
        for address in self.pages():
            page = self.client.get(address)
            self.assertEqual(page.status_code, 200, address)
            html = page.content.decode()
            self.assertIn("m-ui", html, address)
            for word in DEMO_TOOLS:
                self.assertNotIn(word, html, f"{address}: {word}")
            check = Controls()
            check.feed(html)
            self.assertEqual(check.result(), [], address)

    # DN-07: someone already in a cohort is told where they are; nothing on the page offers a new application.
    def test_dn07_an_enrolled_member_continues_their_program_and_is_not_offered_to_apply(self):
        program = ProgramReference.objects.create(scope=Scope.ECOSYSTEM, name="General Technology Foundations")
        version = m.ProgramVersion.objects.create(program=program, number=1, active=True, objectives="Learn by building.")
        cohort = m.Cohort.objects.create(scope=Scope.ECOSYSTEM, created_by=self.manager, title="Inaugural cohort", version=version,
                                         starts=date(2027, 1, 9), ends=date(2027, 2, 5), capacity=40, status="active")
        m.Phase.objects.create(version=version, name="Week 1 · Problem mapping", position=1)
        m.Enrollment.objects.create(cohort=cohort, member=Membership.objects.get(identity=self.member.identity, scope=Scope.ECOSYSTEM))
        self.use(self.member)
        page = self.client.get(reverse("operations:index", args=["programs"]))
        self.assertContains(page, "Continue my program")
        self.assertNotContains(page, reverse("operations:action", args=["catalog", "apply", version.pk]))
        self.assertNotContains(page, "Apply")
        before = (m.Enrollment.objects.count(), Membership.objects.count(), m.Task.objects.count())
        self.client.post(reverse("operations:action", args=["catalog", "apply", version.pk]), {"statement": "Again", "token": str(uuid.uuid4())})
        self.assertEqual((m.Enrollment.objects.count(), Membership.objects.count(), m.Task.objects.count()), before)

    # DN-08: management and ambassadors keep their own pages at every member address, and switching workspace switches design.
    def test_dn08_other_roles_and_other_workspaces_never_get_the_member_design(self):
        for who in (self.manager, self.ambassador):
            self.use(who)
            for address in self.pages():
                page = self.client.get(address)
                self.assertIn(page.status_code, (200, 302, 403, 404), address)
                self.assertNotIn(b"m-ui", page.content, f"{who.role} {address}")
                self.assertNotIn(b"css/member.css", page.content, f"{who.role} {address}")
            self.assertEqual(self.client.get(reverse("member-welcome")).status_code, 403)
        # One person who is both a member and an ambassador sees the design only in the member workspace.
        both = RoleAssignment.objects.create(identity=self.member.identity, role=Role.AMBASSADOR, scope=Scope.ECOSYSTEM)
        self.use(self.member)
        self.assertIn(b"m-ui", self.client.get(reverse("dashboard")).content)
        self.client.post(reverse("switch_workspace"), {"workspace": both.pk})
        for address in (reverse("dashboard"), reverse("operations:index", args=["meetings"]), reverse("operations:account")):
            self.assertNotIn(b"m-ui", self.client.get(address).content, address)
        self.client.post(reverse("switch_workspace"), {"workspace": self.member.pk})
        self.assertIn(b"m-ui", self.client.get(reverse("dashboard")).content)

    # DN-19: one reply per member, changes replace it, and a cancelled meeting offers no reply at all.
    def test_dn19_replying_again_changes_the_one_reply_and_cancelled_meetings_take_none(self):
        self.use(self.member)
        respond = reverse("operations:action", args=["meeting", "respond", self.meeting.pk])
        for answer in ("accepted", "accepted", "tentative", "declined"):
            self.client.post(respond, {"token": str(uuid.uuid4()), "response": answer})
        replies = m.Registration.objects.filter(meeting=self.meeting, participant=self.member)
        self.assertEqual(replies.count(), 1)
        self.assertEqual(replies.get().response, "declined")
        page = self.client.get(reverse("operations:detail", args=["meeting", self.meeting.pk]))
        self.assertContains(page, "Not going")
        # Cancelling sets both the status and the flag (operations/actions.py), as here.
        m.Meeting.objects.filter(pk=self.meeting.pk).update(status=m.Meeting.Status.CANCELLED, cancelled=True)
        page = self.client.get(reverse("operations:detail", args=["meeting", self.meeting.pk]))
        self.assertContains(page, "This meeting was cancelled.")
        self.assertNotContains(page, respond)
        self.assertNotContains(page, "Join online")

    # DN-24: member pages ask the database the same number of questions however many records there are.
    def test_dn24_member_pages_do_not_slow_down_as_records_grow(self):
        self.use(self.member)

        def queries():
            counts = {}
            for address in self.pages():
                with CaptureQueriesContext(connection) as captured:
                    self.assertEqual(self.client.get(address).status_code, 200, address)
                counts[address] = len(captured)
            return counts

        queries()  # first visits create the member's own rows (profile, preferences); count from the second on
        before = queries()
        for number in range(6):
            person = workspace(f"acceptextra{number}", Role.MEMBER, Scope.ECOSYSTEM)
            Post.objects.create(author=person, body=f"Post {number}: what I tried this week")
            self.add_project(f"Extra project {number}")
            self.add_meeting(f"Extra meeting {number}", days=12 + number)
            m.Notice.objects.create(workspace=self.member, module="community", kind="community", target=number + 1,
                                    event_key=f"accept:{number}", title=f"Reply {number}")
        after = queries()
        for address, count in before.items():
            self.assertLessEqual(after[address] - count, 3, f"{address}: {count} -> {after[address]} queries")
            self.assertLess(after[address], 120, address)
