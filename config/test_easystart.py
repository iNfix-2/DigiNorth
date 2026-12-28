"""Easy start: a short registration, a one-line hello first, sentence starters in the post box, About you by tapping, and a
lighter Week 1. Each change is behind its own switch; the switch-off paths are the older tests (test_public_portal,
test_idea_later, test_release1, test_return, test_member_design), which turn these switches off."""
from datetime import timedelta
from urllib.parse import urlsplit
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from config.accounts.models import Role, Scope
from config.behaviour.features import set_feature
from config.behaviour.models import Event
from config.dashboard.member_home import about_card, first_steps, hello_text, pick
from config.engage.drafts import as_submission, progress, steps_of
from config.engage.models import Draft, Post
from config.operations import models as om, policies as p
from config.operations.campaigns import blocked
from config.people import models as m
from config.test_people import workspace

PERSONAL = {"full_name": "Ada Musa", "phone": "+234 800 1234567", "institution": "Air Force Institute of Technology (AFIT), Kaduna",
            "field": "Mechatronics engineering", "current_status": "Undergraduate"}
AGREE = {"processing": "on", "guidelines": "on", "updates": "yes"}


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class ShortRegistrationTests(TestCase):
    def start(self, email="short@example.test", short=True):
        """Join, then set a password from the emailed link."""
        with patch("config.people.intake.deliver_email", return_value={"id": "provider-id"}) as mail, self.captureOnCommitCallbacks(execute=True):
            self.client.post("/join/", {**PERSONAL, "email": email, "consent": "on"})
        if short:
            self.assertIn("choose your interests and send", mail.call_args.args[3])
        token_path = urlsplit(mail.call_args.args[3].split()[-1]).path
        password = "Fixture-passphrase-94753"
        self.assertEqual(self.client.post(token_path, {"password1": password, "password2": password}).status_code, 302)
        return m.ApplicantIntake.objects.get(email=email)

    def send(self, data):
        with patch("config.people.portal.deliver_email", return_value={"id": "x"}), self.captureOnCommitCallbacks(execute=True):
            return self.client.post(reverse("portal-step", args=["review"]), data)

    def test_interests_then_check_and_submit_is_all(self):
        self.start()
        # Any interests, even the ones that used to add the idea and skills steps, go straight to Check and submit.
        self.assertRedirects(self.client.post(reverse("portal-step", args=["interests"]), {"interests": ["Idea development", "Skills development"]}),
                             reverse("portal-step", args=["review"]))
        for step in ("idea", "skills", "commitment"):
            self.assertRedirects(self.client.get(reverse("portal-step", args=[step])), reverse("portal-step", args=["review"]))
        review = self.client.get(reverse("portal-step", args=["review"]))
        self.assertContains(review, "Check and submit")
        self.assertContains(review, "Step 3 of 3")
        for name in ("processing", "guidelines", "updates"):
            self.assertContains(review, f'name="{name}"')
        self.assertNotContains(review, 'name="attachment"')
        self.assertContains(review, "privacy and participation terms")
        # The agreements are needed.
        self.assertEqual(self.send({"updates": "yes"}).status_code, 200)
        self.assertFalse(m.PortalApplication.objects.exists())
        self.assertRedirects(self.send(AGREE), reverse("portal-received"))
        app = m.PortalApplication.objects.get()
        self.assertEqual(app.interests, ["Idea development", "Skills development"])
        self.assertFalse(hasattr(app, "skills") or hasattr(app, "idea"))
        self.assertEqual((app.commitment.processing, app.commitment.guidelines, app.commitment.updates, app.commitment.motivation),
                         (True, True, True, ""))
        self.assertIn("Sent on the short form", app.events.get().note)
        self.assertFalse(blocked(app.email))

        manager = workspace("reviewer", Role.MANAGEMENT, Scope.ECOSYSTEM)
        m.WorkspaceGrant.objects.create(workspace=manager, capability=m.Capability.REVIEW)
        self.client.force_login(manager.identity.user)
        detail = self.client.get(reverse("portal-detail", args=[app.pk]))
        self.assertContains(detail, "After joining")
        self.assertContains(detail, "Agreements")
        self.assertNotContains(detail, "Why join DigiNorth?")       # not listed as unanswered
        self.assertNotContains(detail, "Not yet. They chose to share one")

    def test_no_to_news_is_kept(self):
        self.start()
        self.client.post(reverse("portal-step", args=["interests"]), {"interests": ["Research"]})
        self.assertRedirects(self.send({**AGREE, "updates": "no"}), reverse("portal-received"))
        app = m.PortalApplication.objects.get()
        self.assertFalse(app.commitment.updates)
        self.assertTrue(blocked(app.email))

    def test_answers_saved_on_the_longer_form_are_kept_and_sent(self):
        row = self.start()
        skills = {"topics": ["Software"], "level": "Intermediate", "built": "A site"}
        commitment = {"motivation": "Collaborate", "hours": 4, "processing": True, "guidelines": True, "updates": False}
        row.draft = {**row.draft, "interests": {"interests": ["Skills development"]}, "skills": skills, "commitment": commitment}
        row.confirmed = ["personal", "interests", "skills", "commitment"]
        row.save()
        # Changing interests on the short form keeps what they gave before, including their no to news.
        self.client.post(reverse("portal-step", args=["interests"]), {"interests": ["Skills development", "Research"]})
        row.refresh_from_db()
        self.assertEqual((row.draft["skills"], row.draft["commitment"]["motivation"]), (skills, "Collaborate"))
        self.assertIn("commitment", row.confirmed)
        self.assertTrue(blocked(row.email))
        review = self.client.get(reverse("portal-step", args=["review"]))
        self.assertContains(review, '<option value="no" selected>')
        self.assertRedirects(self.send({**AGREE, "updates": "no"}), reverse("portal-received"))
        app = m.PortalApplication.objects.get()
        self.assertEqual((app.skills.level, app.commitment.motivation, app.commitment.hours, app.commitment.updates), ("Intermediate", "Collaborate", 4, False))

    def test_switched_off_it_is_the_longer_form(self):
        set_feature("short_join", False)
        self.start(short=False)
        self.assertRedirects(self.client.post(reverse("portal-step", args=["interests"]), {"interests": ["Skills development"]}),
                             reverse("portal-step", args=["skills"]))


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class FirstDayTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        # The plan's first win and Week 1 next step (switches first_win, week1_next) are tested in test_plan; these cover the paths before them.
        set_feature("first_win", False)
        set_feature("week1_next", False)
        cls.member = workspace("amina", Role.MEMBER, Scope.ECOSYSTEM)
        cls.peer = workspace("bello", Role.MEMBER, Scope.ECOSYSTEM)
        cls.manager = workspace("esmanager", Role.MANAGEMENT, Scope.ECOSYSTEM)
        for capability in set(m.Capability.values) | set(p.GRANTS.values()):
            m.WorkspaceGrant.objects.get_or_create(workspace=cls.manager, capability=capability)
        cls.task = om.Task.objects.create(scope=Scope.ECOSYSTEM, created_by=cls.manager, title="Week 1: Problem mapping", assignee=cls.member,
                                          reviewer=cls.manager, due=timezone.now() + timedelta(days=20), status=om.Task.Status.ASSIGNED)
        membership = m.Membership.objects.get(identity=cls.member.identity, scope=Scope.ECOSYSTEM)
        m.PortalApplication.objects.create(email="amina@example.test", phone="1", interests=["Research"], member=membership,
                                           field="Computer science", institution="Air Force Institute of Technology (AFIT), Kaduna")
        m.Profile.objects.create(identity=cls.member.identity, interests="Software development, Hardware")

    def use(self, who):
        self.client.force_login(who.identity.user)

    # ---- Say hello first -----------------------------------------------------------------------------------------------

    def test_hello_comes_first_and_is_built_from_what_they_told_us(self):
        self.assertEqual(hello_text(self.member), "Hi everyone, I'm Amina. I study Computer science at AFIT. "
                                                  "I'm interested in software development and hardware.")
        self.use(self.member)
        page = self.client.get(reverse("dashboard"))
        act = page.context["home"]["action"]
        self.assertEqual((act["kind"], act["label"]), ("hello", "Post my hello"))
        self.assertContains(page, "I study Computer science at AFIT")
        self.assertContains(page, 'name="hello_wish"')
        self.assertContains(page, "You can delete it later.")
        self.assertFalse(Post.objects.exists())   # nothing is posted for them
        rows = page.context["home"]["firsts"]["rows"]
        self.assertEqual([row["title"] for row in rows], ["Say hello in one line", "Get a reply from someone",
                                                          "Note one problem you’ve noticed", "Hand in Week 1"])

    def test_posting_the_hello_adds_the_last_line_and_moves_on(self):
        self.use(self.member)
        response = self.client.post(reverse("community-feed"), {"body": hello_text(self.member), "kind": "update", "starter": "hello",
                                                                 "hello_wish": "  a room-finder app for students. ", "back": reverse("dashboard")})
        post = Post.objects.get(author=self.member)
        self.assertRedirects(response, reverse("community-feed") + f"#post-{post.pk}", fetch_redirect_response=False)
        self.assertTrue(post.body.endswith("One thing I'd like to learn or build here is a room-finder app for students."))
        self.assertTrue(Event.objects.filter(kind="post_starter", detail="hello", workspace=self.member).exists())
        self.assertNotEqual(pick(self.member)["kind"], "hello")
        self.assertTrue(first_steps(self.member)["rows"][0]["done"])
        self.assertFalse(first_steps(self.member)["rows"][2]["done"])   # a hello isn't the problem step

    def test_not_now_moves_on_to_the_problem_step(self):
        self.use(self.member)
        self.assertRedirects(self.client.post(reverse("hello-skip")), reverse("dashboard"), fetch_redirect_response=False)
        self.assertEqual(pick(self.member)["kind"], "first-share")
        self.assertEqual(self.client.get(reverse("hello-skip")).status_code, 405)

    def test_switched_off_home_starts_with_the_problem_step(self):
        set_feature("say_hello", False)
        self.assertEqual(pick(self.member)["kind"], "first-share")
        self.assertEqual(first_steps(self.member)["rows"][0]["title"], "Share a problem you’ve noticed")

    # ---- Sentence starters -----------------------------------------------------------------------------------------

    def test_the_post_box_offers_starters(self):
        self.use(self.member)
        page = self.client.get(reverse("community-feed") + "?start=question")
        for label in ("Say hello", "Ask a question", "What I&#x27;m learning", "Looking for a teammate"):
            self.assertContains(page, label)
        self.assertContains(page, "One sentence is enough. Write the way you talk.")
        self.assertContains(page, "I&#x27;m stuck on </textarea>")
        self.client.post(reverse("community-feed"), {"body": "I'm stuck on Django forms.", "kind": "question", "starter": "question"})
        self.assertTrue(Event.objects.filter(kind="post_starter", detail="question").exists())
        # Once they've posted, Say hello isn't offered again.
        self.assertNotContains(self.client.get(reverse("community-feed") + "?compose=1"), 'data-starter="hello"')

    def test_switched_off_the_post_box_is_empty(self):
        set_feature("post_starters", False)
        self.use(self.member)
        page = self.client.get(reverse("community-feed") + "?compose=1")
        self.assertNotContains(page, "data-starter=")
        self.assertContains(page, "What are you working on?")

    # ---- About you, by tapping -------------------------------------------------------------------------------------

    def test_about_you_asks_one_question_at_a_time_and_saves_to_the_profile(self):
        self.use(self.member)
        page = self.client.get(reverse("dashboard"))
        self.assertEqual(page.context["home"]["about"]["key"], "level")
        self.assertContains(page, "Which level are you in?")
        self.assertContains(page, "About you · 1 of 3")
        self.client.post(reverse("about-you"), {"key": "level", "choice": ["Final year", "100 level"]})
        profile = m.Profile.objects.get(identity=self.member.identity)
        self.assertEqual(profile.academic_level, "100 level")   # one answer for a one-answer question, in list order
        self.assertEqual(about_card(self.member)["key"], "skills")
        # Nothing yet is saved as a friendly tag; nothing tapped is refused.
        self.client.post(reverse("about-you"), {"key": "skills"})
        self.assertEqual(about_card(self.member)["key"], "skills")
        self.client.post(reverse("about-you"), {"key": "skills", "choice": ["Nothing yet, I'm here to learn"]})
        profile.refresh_from_db()
        self.assertEqual(profile.skills, "Eager to learn")
        # Interests were already given, so the card is done.
        self.assertIsNone(about_card(self.member))

    def test_skipping_is_remembered(self):
        self.use(self.member)
        self.client.post(reverse("about-you"), {"key": "level", "op": "skip"})
        self.assertEqual(about_card(self.member)["key"], "skills")
        self.client.post(reverse("about-you"), {"key": "skills", "op": "skip"})
        self.assertIsNone(about_card(self.member))
        self.assertEqual(Event.objects.filter(kind="about_skipped").count(), 2)

    def test_interests_keep_words_from_elsewhere(self):
        profile = m.Profile.objects.get(identity=self.peer.identity) if m.Profile.objects.filter(identity=self.peer.identity).exists() \
            else m.Profile.objects.create(identity=self.peer.identity)
        profile.academic_level, profile.skills, profile.interests = "Final year", "Coding", ""
        profile.save()
        self.use(self.peer)
        self.assertEqual(about_card(self.peer)["key"], "interests")
        profile.interests = ""
        profile.save()
        self.client.post(reverse("about-you"), {"key": "interests", "choice": ["Hardware", "Not an option"]})
        profile.refresh_from_db()
        self.assertEqual(profile.interests, "Hardware")

    def test_about_you_is_for_members_and_switchable(self):
        self.use(self.manager)
        self.assertEqual(self.client.post(reverse("about-you"), {"key": "level", "choice": "Final year"}).status_code, 403)
        set_feature("about_you", False)
        self.assertIsNone(about_card(self.member))

    # ---- A lighter Week 1 --------------------------------------------------------------------------------------------

    def test_week1_part_one_starts_with_a_tap_and_needs_one_sentence(self):
        self.use(self.member)
        page = self.client.get(reverse("work-draft", args=[self.task.pk]))
        self.assertContains(page, "Which area is it in?")
        self.assertContains(page, 'value="Farming and food"')
        self.assertContains(page, "Tap an area, then write one sentence.")
        self.client.post(reverse("work-draft", args=[self.task.pk]), {"version": 1, "step": 0, "area": "Transport",
                                                                     "why": "Buses are late, so students miss lectures.", "go": "save"})
        draft = Draft.objects.get(task=self.task)
        self.assertEqual(draft.data["area"], "Transport")
        self.assertEqual(progress(draft), (1, 3))
        self.assertTrue(as_submission(draft)["notes"].startswith("PROBLEM\n\nWhich area is it in?\nTransport"))
        # Only the listed areas are kept.
        self.client.post(reverse("work-draft", args=[self.task.pk]), {"version": draft.version, "step": 0, "area": "Forex", "go": "save"})
        draft.refresh_from_db()
        self.assertEqual(draft.data["area"], "")

    def test_week1_parts_two_and_three_need_less(self):
        draft = Draft.objects.create(task=self.task, author=self.member, form="week1",
                                     data={"why": "Late buses", "learn": "Python", "exploring": True, "next": "Ask five students"})
        self.assertEqual(progress(draft), (3, 3))
        set_feature("week1_light", False)
        self.assertEqual(progress(draft), (0, 3))
        self.assertNotIn("chips", steps_of(draft)[0])


class PhoneAppTests(TestCase):
    """The short registration and the hello card are website-only: the phone app's screens don't show them yet, so the app
    keeps the older way (its own tests in config.mobile.tests walk the longer registration and expect the first step on Home)."""

    def test_app_keeps_the_longer_form_and_the_website_does_not_inherit_it(self):
        from config.behaviour.features import NATIVE_CLIENT
        from config.people.portal import steps
        app = {**PERSONAL, "email": "phone@example.test", "consent": "on"}
        with patch("config.people.intake.deliver_email", return_value={"id": "x"}) as mail, self.captureOnCommitCallbacks(execute=True):
            response = self.client.post("/api/mobile/v1/registration", app, content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content[:200])
        self.assertNotIn("choose your interests and send", mail.call_args.args[3])
        # The app's mark is cleared after its request, so the next website request in the same worker gets the short form.
        self.assertFalse(NATIVE_CLIENT.get())
        self.assertEqual(steps({}), ["personal", "interests", "review"])
        token = NATIVE_CLIENT.set(True)
        try:
            self.assertIn("idea", steps({"interests": {"interests": ["Idea development"]}}))
        finally:
            NATIVE_CLIENT.reset(token)
        with patch("config.people.intake.deliver_email", return_value={"id": "y"}) as mail, self.captureOnCommitCallbacks(execute=True):
            self.client.post("/join/", {**PERSONAL, "email": "web@example.test", "consent": "on"})
        self.assertIn("choose your interests and send", mail.call_args.args[3])
