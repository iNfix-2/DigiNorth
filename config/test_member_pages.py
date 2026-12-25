"""The approved member design, Checkpoint B (Design_Reference screens 05-38): the member pages on real records.

Each page is the member's own view of records DigiNorth already keeps. Management and the other roles keep their pages."""
import re
import uuid
from datetime import date, timedelta

from django.template import Context, Template
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from config.accounts.member_links import destination_label, member_destination
from config.accounts.models import Role, Scope
from config.engage.models import DirectoryChoice, Opening, PortfolioEntry, Question
from config.operations import models as m, policies as p
from config.people.models import Capability, Membership, Profile, ProgramReference, WorkspaceGrant
from config.test_people import workspace

PROTOTYPE_ONLY = ("Prototype guide", "Continue as Amina", "Next visit", "Reset prototype", "Use sample text", "Sign out of demo",
                  "inside this prototype")


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class MemberPagesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.member = workspace("pagesmember", Role.MEMBER, Scope.ECOSYSTEM)
        cls.lead = workspace("pageslead", Role.MEMBER, Scope.ECOSYSTEM)
        cls.manager = workspace("pagesmanager", Role.MANAGEMENT, Scope.ECOSYSTEM)
        for capability in set(Capability.values) | set(p.GRANTS.values()):
            WorkspaceGrant.objects.get_or_create(workspace=cls.manager, capability=capability)
        stage = m.ProjectStage.objects.create(scope=Scope.ECOSYSTEM, name="Prototype", position=100)
        cls.open_team = m.Project.objects.create(title="AFIT Nest", objectives="Help students find housing.", stage=stage, lead=cls.lead,
                                                 created_by=cls.manager, scope=Scope.ECOSYSTEM)
        Opening.objects.create(project=cls.open_team, looking_for="Help students find housing.", roles="Product design",
                               first_task="Check three listings.", opened_by=cls.lead)
        cls.closed_team = m.Project.objects.create(title="Back office", objectives="Internal records.", stage=stage, lead=cls.manager,
                                                   created_by=cls.manager, scope=Scope.ECOSYSTEM)
        cls.task = m.Task.objects.create(scope=Scope.ECOSYSTEM, created_by=cls.manager, title="Week 1: Problem mapping", assignee=cls.member,
                                         reviewer=cls.manager, due=timezone.now() + timedelta(days=20), status=m.Task.Status.ASSIGNED)
        starts = timezone.now() + timedelta(days=10)
        cls.meeting = m.Meeting.objects.create(scope=Scope.ECOSYSTEM, created_by=cls.manager, title="DigiNorth Homebrew",
                                               purpose="Meet the cohort.", agenda="Introductions and problem groups.",
                                               format=m.Meeting.Format.HYBRID, location="Hall A1, AFIT Kaduna", starts=starts,
                                               ends=starts + timedelta(minutes=90), status=m.Meeting.Status.SCHEDULED,
                                               audience=m.Meeting.Audience.SCOPE)
        m.Registration.objects.create(meeting=cls.meeting, participant=cls.member)

    def use(self, who):
        self.client.force_login(who.identity.user)

    def assert_member_page(self, response, template):
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, template)
        for word in PROTOTYPE_ONLY:
            self.assertNotContains(response, word)

    # ---- Projects ------------------------------------------------------------------------------------------------------

    def test_project_page_opens_for_teams_a_member_can_join_and_not_for_others(self):
        self.use(self.member)
        page = self.client.get(reverse("project-page", args=[self.open_team.pk]))
        self.assert_member_page(page, "member/pages/project.html")
        self.assertContains(page, "AFIT Nest")
        self.assertEqual(self.client.get(reverse("project-page", args=[self.closed_team.pk])).status_code, 404)
        # Once a member is on the team, the page is theirs even without an opening.
        m.ProjectMember.objects.create(project=self.closed_team, participant=self.member)
        self.assertEqual(self.client.get(reverse("project-page", args=[self.closed_team.pk])).status_code, 200)

    def test_catalogue_tabs_for_members_and_the_shared_page_for_management(self):
        self.use(self.member)
        for tab in ("all", "for-you", "teams", "saved"):
            page = self.client.get(reverse("open-projects") + f"?tab={tab}")
            self.assert_member_page(page, "member/pages/projects.html")
        self.assertContains(self.client.get(reverse("open-projects")), reverse("project-page", args=[self.open_team.pk]))
        self.use(self.manager)
        self.assertTemplateNotUsed(self.client.get(reverse("open-projects")), "member/pages/projects.html")

    # ---- Meetings ------------------------------------------------------------------------------------------------------

    def test_meetings_page_shows_the_next_meeting_and_saves_a_reply(self):
        self.use(self.member)
        page = self.client.get(reverse("operations:index", args=["meetings"]))
        self.assert_member_page(page, "member/pages/meetings.html")
        self.assertContains(page, "Hall A1, AFIT Kaduna")
        self.assertContains(page, "Introductions and problem groups.")
        self.assertContains(page, "Confirm attendance")
        self.assertContains(page, 'value="tentative"')
        reply = self.client.post(reverse("operations:action", args=["meeting", "respond", self.meeting.pk]),
                                 {"token": str(uuid.uuid4()), "response": "tentative"})
        self.assertEqual(reply.status_code, 302)
        self.assertEqual(m.Registration.objects.get(meeting=self.meeting, participant=self.member).response, "tentative")
        detail = self.client.get(reverse("operations:detail", args=["meeting", self.meeting.pk]))
        self.assert_member_page(detail, "member/pages/meetings.html")
        self.assertContains(detail, "Maybe · Change")
        # A filtered or tabbed link still opens the shared page, so older links keep working.
        self.assertTemplateNotUsed(self.client.get(reverse("operations:index", args=["meetings"]) + "?tab=past"), "member/pages/meetings.html")
        self.use(self.manager)
        self.assertTemplateNotUsed(self.client.get(reverse("operations:index", args=["meetings"])), "member/pages/meetings.html")

    # ---- Programs ------------------------------------------------------------------------------------------------------

    def test_programs_page_shows_the_enrolled_cohort_or_an_honest_empty_state(self):
        self.use(self.member)
        empty = self.client.get(reverse("operations:index", args=["programs"]))
        self.assert_member_page(empty, "member/pages/programs.html")
        self.assertContains(empty, "You're not in a program yet", html=False)
        program = ProgramReference.objects.create(scope=Scope.ECOSYSTEM, name="General Technology Foundations")
        version = m.ProgramVersion.objects.create(program=program, number=1, active=True, objectives="Learn by building.")
        cohort = m.Cohort.objects.create(scope=Scope.ECOSYSTEM, created_by=self.manager, title="Inaugural cohort", version=version,
                                         starts=date(2027, 1, 9), ends=date(2027, 2, 5), capacity=40, status="active")
        week1 = m.Phase.objects.create(version=version, name="Week 1 · Problem mapping", position=1)
        m.Phase.objects.create(version=version, name="Week 2 · Practical workshops", position=2)
        enrollment = m.Enrollment.objects.create(cohort=cohort, member=Membership.objects.get(identity=self.member.identity, scope=Scope.ECOSYSTEM))
        m.PhaseEnrollment.objects.create(enrollment=enrollment, phase=week1)
        m.Task.objects.filter(pk=self.task.pk).update(cohort=cohort)
        page = self.client.get(reverse("operations:index", args=["programs"]))
        for text in ("General Technology Foundations", "Inaugural cohort · 9 Jan – 5 Feb 2027", "Week 2 · Practical workshops",
                     "Not open yet", "Continue my program", "DigiNorth Homebrew"):
            self.assertContains(page, text)

    # ---- People --------------------------------------------------------------------------------------------------------

    def test_people_page_describes_each_person_and_respects_the_directory_choice(self):
        hidden = workspace("pageshidden", Role.MEMBER, Scope.ECOSYSTEM)
        DirectoryChoice.objects.create(workspace=hidden, hidden=True)
        self.use(self.member)
        page = self.client.get(reverse("members"))
        self.assert_member_page(page, "member/pages/members.html")
        self.assertContains(page, "<h1>People</h1>", html=False)
        self.assertContains(page, "Project lead · AFIT Nest")
        self.assertNotContains(page, "Pageshidden")
        self.assertContains(page, "Hide me from People")
        card = self.client.get(reverse("member-card", args=[self.lead.pk]))
        self.assert_member_page(card, "member/pages/member.html")
        self.assertEqual(self.client.get(reverse("member-card", args=[hidden.pk])).status_code, 404)

    # ---- Portfolio -----------------------------------------------------------------------------------------------------

    def approve_task(self):
        submission = self.task.submissions.create(author=self.member, version=1, notes="Week 1")
        m.WorkReview.objects.create(submission=submission, reviewer=self.manager, status=m.Task.Status.APPROVED, feedback="Good.")
        m.Task.objects.filter(pk=self.task.pk).update(status=m.Task.Status.APPROVED, completed=timezone.now())

    def test_portfolio_offers_evidence_and_shares_only_when_the_member_ticks_the_box(self):
        self.approve_task()
        self.use(self.member)
        page = self.client.get(reverse("portfolio"))
        self.assert_member_page(page, "member/pages/portfolio.html")
        self.assertContains(page, "Available evidence")
        self.assertContains(page, f'data-dialog="add-work-{self.task.pk}"')
        add = {"op": "add", "source": "work", "source_id": self.task.pk, "title": "Week 1", "summary": "Mapped a problem.",
               "role": "Research", "happened": timezone.localdate().isoformat()}
        self.client.post(reverse("portfolio"), add)
        entry = PortfolioEntry.objects.get(member=self.member)
        self.assertEqual((entry.visibility, entry.verified), (PortfolioEntry.Visibility.PRIVATE, PortfolioEntry.Verified.REVIEWER))
        self.assertNotContains(self.client.get(reverse("portfolio") + "?preview=1"), "Mapped a problem.")
        entry.delete()
        self.client.post(reverse("portfolio"), {**add, "share": "1"})
        self.assertEqual(PortfolioEntry.objects.get(member=self.member).visibility, PortfolioEntry.Visibility.MEMBERS)
        preview = self.client.get(reverse("portfolio") + "?preview=1")
        self.assertContains(preview, "Member preview")
        self.assertContains(preview, "Mapped a problem.")
        self.assertContains(self.client.get(reverse("portfolio")), "View in portfolio")

    # ---- Settings and notifications ------------------------------------------------------------------------------------

    def test_settings_page_shows_every_switch_so_saving_changes_only_what_the_member_changed(self):
        self.use(self.member)
        page = self.client.get(reverse("operations:account"))
        self.assert_member_page(page, "member/pages/settings.html")
        html = page.content.decode()
        names = re.findall(r'name="([a-z_]+:[a-z_]+)"', html)
        categories = [value for value, _ in m.NotificationPreference.CATEGORY_CHOICES]
        channels = [value for value, _ in m.NotificationPreference.CHANNEL_CHOICES]
        for category in categories:
            for channel in channels:
                self.assertIn(f"{category}:{channel}", names)
        self.assertEqual(len([name for name in names if name.startswith("email:")]), 5)
        checked = re.findall(r'name="([a-z_]+:[a-z_]+)" checked', html)
        data = {name: "on" for name in checked if name != "community:email"}
        saved = self.client.post(reverse("operations:notification-preferences"), data)
        self.assertRedirects(saved, reverse("operations:account") + "#notifications", fetch_redirect_response=False)
        off = list(self.member.notification_preferences.filter(enabled=False).values_list("category", "channel"))
        self.assertEqual(off, [("community", "email")])
        self.assertRedirects(self.client.get(reverse("operations:notification-preferences")), reverse("operations:account") + "#notifications",
                             fetch_redirect_response=False)
        self.use(self.manager)
        self.assertTemplateUsed(self.client.get(reverse("operations:notification-preferences")), "operations/preferences.html")

    def test_notifications_page_has_the_three_lists_and_marks_all_read(self):
        m.Notice.objects.create(workspace=self.member, module="work", kind="task", target=self.task.pk, event_key="review:1",
                                title="Work revision requested", body="", link="")
        self.use(self.member)
        page = self.client.get(reverse("operations:inbox"))
        self.assert_member_page(page, "member/pages/notifications.html")
        for text in ("All", "Needs you", "Updates", "Mark all read", "Work revision requested"):
            self.assertContains(page, text)
        self.client.post(reverse("operations:notifications-read-all"))
        self.assertFalse(self.member.operations_notices.filter(read__isnull=True).exists())

    # ---- Access --------------------------------------------------------------------------------------------------------

    def test_welcome_saves_interests_keeps_other_words_and_goes_where_the_member_chose(self):
        Profile.objects.update_or_create(identity=self.member.identity, defaults={"interests": "Robotics"})
        self.use(self.member)
        page = self.client.get(reverse("member-welcome"))
        self.assert_member_page(page, "member/pages/welcome.html")
        chosen = self.client.post(reverse("member-welcome"), {"goal": "help", "interest": ["Hardware", "Writing", "Not offered"]})
        self.assertRedirects(chosen, reverse("open-projects") + "?tab=for-you", fetch_redirect_response=False)
        self.assertEqual(Profile.objects.get(identity=self.member.identity).interests, "Hardware, Writing, Robotics")
        skipped = self.client.post(reverse("member-welcome"), {"op": "skip", "goal": "learn", "interest": ["Product design"]})
        self.assertRedirects(skipped, reverse("operations:index", args=["work"]), fetch_redirect_response=False)
        self.assertEqual(Profile.objects.get(identity=self.member.identity).interests, "Hardware, Writing, Robotics")
        self.use(self.manager)
        self.assertEqual(self.client.get(reverse("member-welcome")).status_code, 403)

    def test_sign_in_says_where_a_link_goes_without_naming_the_record(self):
        question = Question.objects.create(project=self.open_team, prompt="Secret listing question?", owner=self.lead, created_by=self.lead,
                                           status=Question.Status.OPEN, opens=timezone.now(), minutes=1)
        target = reverse("question", args=[question.pk])
        self.assertEqual(member_destination(reverse("project-page", args=[1])), reverse("project-page", args=[1]))
        self.assertEqual(member_destination(reverse("member-welcome")), reverse("member-welcome"))
        page = self.client.get(reverse("login") + f"?next={target}")
        self.assertContains(page, "Sign in to answer a project question.")
        self.assertNotContains(page, "Secret listing question")
        self.assertNotContains(page, "AFIT Nest")
        self.assertEqual(destination_label("https://example.com/"), "")
        self.assertNotContains(self.client.get(reverse("login") + "?next=https://example.com/"), "straight back")

    def test_since_writes_times_the_way_the_design_does(self):
        render = Template("{% load member_shell %}{{ when|since }}")
        now = timezone.now()
        self.assertEqual(render.render(Context({"when": now})), "Just now")
        self.assertEqual(render.render(Context({"when": now - timedelta(minutes=18)})), "18 min ago")
        self.assertEqual(render.render(Context({"when": now - timedelta(hours=3)})), "3 hr ago")
        self.assertEqual(render.render(Context({"when": None})), "")
