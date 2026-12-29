"""The approved member design (Design_Reference screens 01-06): the member shell, Home's panels and their real data."""
from datetime import timedelta

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from config.accounts.models import Role, Scope
from config.engage.models import Answer, Challenge, Change, DirectoryChoice, Draft, Opening, Post, Question, Switch, Visit
from config.operations import models as m, policies as p
from config.people.models import Capability, Profile, WorkspaceGrant
from config.test_people import workspace

PROTOTYPE_ONLY = ("Prototype guide", "Continue as Amina", "Next visit", "Reset prototype", "Preview size", "data-a=")


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class MemberDesignTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from config.behaviour.features import set_feature
        # Home before Easy start's hello (its switch-off path); test_easystart covers the hello.
        set_feature("say_hello", False)
        # The plan's first win and Week 1 next step (switches first_win, week1_next) are tested in test_plan; these cover the paths before them.
        set_feature("first_win", False)
        set_feature("week1_next", False)
        cls.member = workspace("designmember", Role.MEMBER, Scope.ECOSYSTEM)
        cls.lead = workspace("designlead", Role.MEMBER, Scope.ECOSYSTEM)
        cls.peer = workspace("designpeer", Role.MEMBER, Scope.ECOSYSTEM)
        cls.manager = workspace("designmanager", Role.MANAGEMENT, Scope.ECOSYSTEM)
        for capability in set(Capability.values) | set(p.GRANTS.values()):
            WorkspaceGrant.objects.get_or_create(workspace=cls.manager, capability=capability)
        stage = m.ProjectStage.objects.create(scope=Scope.ECOSYSTEM, name="Prototype", position=100)
        cls.project = m.Project.objects.create(title="AFIT Nest", objectives="Help students find housing.", stage=stage, lead=cls.lead,
                                               created_by=cls.manager, scope=Scope.ECOSYSTEM)
        cls.task = m.Task.objects.create(scope=Scope.ECOSYSTEM, created_by=cls.manager, title="Week 1: Problem mapping", assignee=cls.member,
                                         reviewer=cls.manager, due=timezone.now() + timedelta(days=20), status=m.Task.Status.ASSIGNED)
        Switch.objects.create(key="rhythm", on=True)

    def use(self, who):
        self.client.force_login(who.identity.user)

    def home(self):
        return self.client.get(reverse("dashboard"))

    # ---- Shell ---------------------------------------------------------------------------------------------------------

    def test_members_get_the_member_shell_and_other_roles_keep_theirs(self):
        from config.behaviour.features import set_feature
        set_feature("menu_lite", False)   # the menu before Release 1 (its switch-off path); test_release1 covers the new one
        self.use(self.member)
        page = self.home()
        html = page.content.decode()
        # 'm-lively' comes from the illustrations switch (on by default); test_visual checks it on and off.
        self.assertIn('class="m-ui m-lively m-home"', html)
        self.assertContains(page, "css/member.css")
        labels = ["Home", "My work", "Community", "Projects", "Meetings", "Programs", "People", "My portfolio", "Saved", "Settings",
                  "Help &amp; support"]
        positions = [html.index(f"<span>{label}</span>") for label in labels]
        self.assertEqual(positions, sorted(positions))
        self.assertContains(page, '<span class="m-counter" aria-label="1 to do">1</span>', html=False)  # one open task
        self.assertContains(page, 'aria-controls="mobile-menu"')  # More opens the bottom sheet
        self.assertContains(page, "Opportunities")
        self.assertNotContains(page, 'class="sidebar"')
        for word in PROTOTYPE_ONLY:
            self.assertNotContains(page, word)
        # Another member page keeps the shell, with its own row active.
        work = self.client.get(reverse("operations:index", args=["work"])).content.decode()
        self.assertRegex(work, r'<a class="m-navitem" href="[^"]+" data-tour="nav-work" aria-current="page">')
        people = self.client.get(reverse("members")).content.decode()
        self.assertRegex(people, r'data-tour="nav-people" aria-current="page"')
        self.use(self.manager)
        manager = self.home()
        self.assertNotContains(manager, "css/member.css")
        self.assertNotContains(manager, "m-ui")

    # ---- Next step and progress ----------------------------------------------------------------------------------------

    def test_a_returning_member_continues_the_section_they_have_not_written(self):
        Draft.objects.create(task=self.task, author=self.member, form="week1", step=1, version=2,
                             data={"who": "First-year students.", "why": "They miss early classes."})
        self.use(self.member)
        home = self.home().context["home"]
        act = home["action"]
        self.assertEqual((act["kind"], act["title"], act["label"], act["minutes"]),
                         ("draft", "Continue your problem map", "Continue my draft", 3))
        # The lighter Week 1 (on by default) asks only for a few words here; the full wording is tested in test_week1_help.
        self.assertEqual(act["detail"], "Say what you'd like to learn, in a few words.")
        self.assertTrue(act["url"].endswith("?step=1"))
        work = home["progress"]
        self.assertEqual((work["week"], work["title"], work["status"], work["percent"]), ("Week 1", "Problem mapping", "1 of 3 sections drafted", 33))
        self.assertEqual([(s["title"], s["complete"], s["current"]) for s in work["sections"]],
                         [("Identify a problem", True, False), ("Skills & learning goals", False, True), ("Feedback & next step", False, False)])
        self.assertRegex(work["deadline"], r"^Due \d{1,2} [A-Z][a-z]{2} \d{4}, \d{1,2}(:\d\d)? (am|pm) WAT$")

    def test_a_complete_draft_is_reviewed_before_submitting_and_submitted_work_is_not_reopened(self):
        Draft.objects.create(task=self.task, author=self.member, form="week1", version=4, data={
            "who": "Students", "why": "Late buses", "skill": "Talking", "learn": "Apps", "question": "Bus times?",
            "peer": "Name the route.", "next": "Count late buses."})
        self.use(self.member)
        act = self.home().context["home"]["action"]
        self.assertEqual((act["kind"], act["label"]), ("ready", "Review my work"))
        self.assertEqual(act["url"], reverse("work-draft-preview", args=[self.task.pk]))
        m.Task.objects.filter(pk=self.task.pk).update(status=m.Task.Status.SUBMITTED)
        home = self.home().context["home"]
        self.assertNotEqual(home["action"]["kind"], "ready")
        self.assertEqual(home["progress"]["status"], "Submitted · waiting for review")
        self.assertEqual([s["url"] for s in home["progress"]["sections"]], [reverse("work-draft", args=[self.task.pk])] * 3)

    def test_returned_work_says_so_and_approved_work_offers_the_portfolio(self):
        submission = self.task.submissions.create(author=self.member, version=1, notes="Draft")
        m.WorkReview.objects.create(submission=submission, reviewer=self.manager, status=m.Task.Status.REVISION,
                                    feedback="Add one specific example.")
        m.Task.objects.filter(pk=self.task.pk).update(status=m.Task.Status.REVISION)
        self.use(self.member)
        home = self.home().context["home"]
        self.assertEqual((home["action"]["title"], home["action"]["label"], home["action"]["detail"]),
                         ("One change to make", "Make the change", "Add one specific example."))
        self.assertTrue(home["progress"]["status"].startswith("One change to make"))
        m.Task.objects.filter(pk=self.task.pk).update(status=m.Task.Status.APPROVED, completed=timezone.now())
        act = self.home().context["home"]["action"]
        self.assertEqual((act["kind"], act["label"]), ("portfolio", "Add to portfolio"))
        self.assertIn(f"add=work&id={self.task.pk}", act["url"])

    def test_a_used_answer_leads_home_and_names_the_team(self):
        from config.engage.questions import announce
        question = Question.objects.create(project=self.project, prompt="What would you check first?", owner=self.lead,
                                           created_by=self.lead, status=Question.Status.OPEN, opens=timezone.now() - timedelta(days=1))
        answer = Answer.objects.create(question=question, member=self.member, choice="Availability")
        change = Change.objects.create(question=question, author=self.lead, summary="Listings now show availability.")
        change.used.add(answer)
        announce(change, [answer])
        self.use(self.member)
        home = self.home().context["home"]
        self.assertEqual((home["action"]["title"], home["action"]["label"], home["action"]["minutes"]),
                         ("AFIT Nest used your suggestion", "See what changed", 2))
        row = home["activity"]["rows"][0]
        self.assertEqual((row["headline"], row["actor"]), ("AFIT Nest used your suggestion", self.lead))

    # ---- Activity ------------------------------------------------------------------------------------------------------

    def test_activity_heading_is_honest_about_what_is_new(self):
        self.use(self.member)
        first = self.home()
        self.assertEqual(first.context["home"]["activity"]["title"], "Explore DigiNorth")
        self.assertContains(first, "You’re up to date. New replies and decisions will appear here.")
        Visit.objects.create(workspace=self.member, path="/dashboard/", started=timezone.now() - timedelta(days=2))
        post = Post.objects.create(author=self.peer, project=self.project, body="Help us test the new listing page.")
        since = self.home().context["home"]["activity"]
        self.assertEqual(since["title"], "Since your last visit")
        self.assertEqual((since["rows"][0]["verb"], since["rows"][0]["subject"], since["rows"][0]["tail"]), ("shared a", "AFIT Nest", " update"))
        self.assertEqual(since["rows"][0]["url"], reverse("community-post", args=[post.pk]))
        Visit.objects.create(workspace=self.member, path="/dashboard/", started=timezone.now() - timedelta(hours=2))
        Post.objects.filter(pk=post.pk).update(created=timezone.now() - timedelta(hours=5))
        self.assertEqual(self.home().context["home"]["activity"]["title"], "Recent activity")

    def test_activity_shows_at_most_three_rows_and_respects_directory_privacy(self):
        Profile.objects.update_or_create(identity=self.peer.identity, defaults={"photo": b"\xff\xd8fake"})
        for n in range(4):
            Post.objects.create(author=self.peer, body=f"Post number {n}")
        Challenge.objects.create(title="Introduce yourself", brief="Say hello.", starts=timezone.now() - timedelta(hours=1),
                                 ends=timezone.now() + timedelta(days=5), created_by=self.manager)
        self.use(self.member)
        rows = self.home().context["home"]["activity"]["rows"]
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["photo"], reverse("member-photo", args=[self.peer.pk]))
        DirectoryChoice.objects.create(workspace=self.peer, hidden=True)
        rows = self.home().context["home"]["activity"]["rows"]
        self.assertEqual(rows[0]["photo"], "")
        self.assertEqual(rows[0]["initials"], "DF")  # Designpeer Fixture
        self.assertNotIn(self.peer.pk, [person.pk for person in self.home().context["home"]["people"]])

    # ---- Meeting and projects ------------------------------------------------------------------------------------------

    def test_meeting_card_has_the_date_tile_time_place_and_reply(self):
        from zoneinfo import ZoneInfo
        from datetime import datetime
        day = (timezone.now() + timedelta(days=10)).astimezone(ZoneInfo("Africa/Lagos"))
        starts = datetime(day.year, day.month, day.day, 10, 0, tzinfo=ZoneInfo("Africa/Lagos"))
        meeting = m.Meeting.objects.create(scope=Scope.ECOSYSTEM, created_by=self.manager, title="DigiNorth Homebrew", purpose="Meet",
                                           format=m.Meeting.Format.HYBRID, location="Hall A1, AFIT Kaduna", starts=starts,
                                           ends=starts + timedelta(minutes=90), status=m.Meeting.Status.SCHEDULED,
                                           audience=m.Meeting.Audience.SCOPE)
        registration = m.Registration.objects.create(meeting=meeting, participant=self.member)
        self.use(self.member)
        card = self.home().context["home"]["meeting"]
        self.assertEqual((card["month"], card["day"], card["time"], card["location"]),
                         (f"{starts:%b}".upper(), f"{starts:%d}", f"{starts:%a}, 10:00 – 11:30 am WAT", "Hall A1, AFIT Kaduna · Hybrid"))
        self.assertContains(self.home(), "Confirm attendance")
        registration.response = m.Registration.Response.ACCEPTED
        registration.save()
        page = self.home()
        self.assertContains(page, "You’re going")
        self.assertContains(page, "Change response")

    def test_project_cards_save_with_a_real_form_and_honour_not_for_me(self):
        Opening.objects.create(project=self.project, looking_for="Help students find housing near campus.", roles="Product design",
                               first_task="Check three listings.", opened_by=self.lead)
        Visit.objects.create(workspace=self.lead, path="/dashboard/", started=timezone.now())
        self.use(self.member)
        page = self.home()
        cards = page.context["home"]["projects"]
        self.assertEqual([(card["name"], card["tag"]) for card in cards], [("AFIT Nest", "Product design")])
        self.assertContains(page, f'action="{reverse("recommend-choose")}"')
        self.assertContains(page, 'name="csrfmiddlewaretoken"')
        self.assertContains(page, 'aria-label="Save AFIT Nest"')
        self.client.post(reverse("recommend-choose"), {"project": self.project.pk, "op": "save", "next": "/dashboard/"})
        self.assertContains(self.home(), "Saved. Remove AFIT Nest from saved")
        self.client.post(reverse("recommend-choose"), {"project": self.project.pk, "op": "dismiss", "next": "/dashboard/"})
        self.assertEqual(self.home().context["home"]["projects"], [])
