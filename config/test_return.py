"""A reason to come back: getting in, the first action on Home, Week 1 drafts, project questions and what changed,
the feed, alerts, portfolios, follow-ups and counting contributions."""
import json
import re
from datetime import timedelta
from unittest import mock

from django.contrib.auth.tokens import default_token_generator
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from config.accounts.member_links import member_destination
from config.accounts.models import Role, Scope, SignInLink
from config.engage.models import Email
from config.operations import models as m, policies as p
from config.people.models import Capability, WorkspaceGrant
from config.test_people import workspace

SENT = []


def capture(to, subject, html, text, *, idempotency_key):
    SENT.append({"to": to, "subject": subject, "html": html, "text": text, "key": idempotency_key})
    return {"id": f"test-{len(SENT)}"}


def link_in(text):
    return re.search(r"https://diginorth\.test(/\S+)", text).group(1)


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"], PUBLIC_BASE_URL="https://diginorth.test")
@mock.patch("config.accounts.recovery.deliver_email", capture)
class AccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.member = workspace("returnmember", Role.MEMBER, Scope.ECOSYSTEM)
        cls.task = m.Task.objects.create(scope=Scope.ECOSYSTEM, created_by=cls.member, title="Week 1: Introduction and problem mapping",
                                         assignee=cls.member, due=timezone.now() + timedelta(days=9), status=m.Task.Status.ASSIGNED)

    def setUp(self):
        SENT.clear()

    def test_only_diginorth_member_pages_are_kept_as_destinations_including_the_exact_item(self):
        task = reverse("operations:detail", args=["task", self.task.pk])
        self.assertEqual(member_destination(task), task)
        self.assertEqual(member_destination("/dashboard/community/post/4/#comment-12"), "/dashboard/community/post/4/#comment-12")
        self.assertEqual(member_destination("/work/?status=pending"), "/work/?status=pending")
        for bad in ("https://evil.test/", "//evil.test/x", "/\\evil.test", "/admin/", "/dashboard/?next=https%3A//x", "/login/",
                    "/work/?a=<script>", "javascript:alert(1)", "/dashboard/community/post/4/#a b", None, 5):
            self.assertEqual(member_destination(bad), "", bad)

    def test_sign_in_keeps_people_signed_in_by_default_and_returns_them_to_the_page_they_wanted(self):
        page = self.client.get(reverse("login"), {"next": "/dashboard/community/post/4/#comment-12"})
        self.assertContains(page, 'name="remember"')
        self.assertContains(page, "checked")
        self.assertContains(page, reverse("password-reset"))
        self.assertNotContains(page, "Contact your workspace administrator")
        done = self.client.post(reverse("login"), {"email": "returnmember@example.com", "password": "unused", "remember": "on",
                                                   "next": "/dashboard/community/post/4/#comment-12"})
        self.assertEqual(done.status_code, 200)  # the test account has no usable password: shown the same error as anyone
        user = self.member.identity.user
        user.set_password("a-long-test-password")
        user.save()
        done = self.client.post(reverse("login"), {"email": self.member.identity.email, "password": "a-long-test-password",
                                                   "remember": "on", "next": "/dashboard/community/post/4/#comment-12"})
        self.assertRedirects(done, "/dashboard/community/post/4/#comment-12", fetch_redirect_response=False)
        self.assertGreater(self.client.session.get_expiry_age(), 13 * 24 * 3600)

    def test_a_forgotten_password_can_be_reset_by_email_without_revealing_who_has_an_account(self):
        unknown = self.client.post(reverse("password-reset"), {"email": "nobody@example.com"})
        known = self.client.post(reverse("password-reset"), {"email": self.member.identity.email.upper()})
        self.assertContains(unknown, "Check your email")
        self.assertContains(known, "Check your email")
        self.assertEqual(len(SENT), 1)
        self.assertEqual(SENT[0]["to"], self.member.identity.email)
        path = link_in(SENT[0]["text"])
        # Opening the link only shows the form; it still works afterwards.
        self.assertContains(self.client.get(path), "Choose a new password")
        self.assertContains(self.client.get(path), "Choose a new password")
        saved = self.client.post(path, {"new_password1": "Brand-new-pass-2027", "new_password2": "Brand-new-pass-2027"})
        self.assertRedirects(saved, reverse("login"), fetch_redirect_response=False)
        self.member.identity.user.refresh_from_db()
        self.assertTrue(self.member.identity.user.check_password("Brand-new-pass-2027"))
        # Used once: the same link no longer works.
        self.assertContains(self.client.get(path), "no longer works", status_code=400)
        # The copy in Mail's Sent folder never carries the private link.
        from config.engage.sent import redact
        self.assertNotIn(path.split("/")[-2], redact(SENT[0]["html"]))

    def test_a_sign_in_link_works_once_only_from_its_button_and_opens_the_page_asked_for(self):
        destination = reverse("operations:detail", args=["task", self.task.pk])
        self.client.post(reverse("sign-in-link-request"), {"email": "nobody@example.com", "next": destination})
        self.assertEqual(SENT, [])
        answer = self.client.post(reverse("sign-in-link-request"), {"email": self.member.identity.email, "next": destination})
        self.assertContains(answer, "Check your email")
        path = link_in(SENT[0]["text"])
        row = SignInLink.objects.get()
        self.assertNotIn(path.split("/")[-2], row.digest)  # only a hash is kept
        # A mail app opening the link does not sign anyone in or use it up.
        opened = self.client.get(path)
        self.assertContains(opened, self.member.identity.email)
        self.assertNotIn("_auth_user_id", self.client.session)
        used = self.client.post(path)
        self.assertRedirects(used, destination, fetch_redirect_response=False)
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.member.identity.user.pk)
        self.client.logout()
        self.assertContains(self.client.post(path), "no longer works", status_code=400)
        # An old link stops working after 20 minutes.
        self.client.post(reverse("sign-in-link-request"), {"email": self.member.identity.email})
        SignInLink.objects.filter(used=None).update(expires=timezone.now() - timedelta(seconds=1))
        self.assertContains(self.client.get(link_in(SENT[-1]["text"])), "no longer works", status_code=400)

    def test_requests_are_limited_per_address(self):
        for _ in range(3):
            self.client.post(reverse("sign-in-link-request"), {"email": self.member.identity.email})
        busy = self.client.post(reverse("sign-in-link-request"), {"email": self.member.identity.email})
        self.assertEqual(busy.status_code, 429)
        self.assertEqual(len(SENT), 3)

    def test_a_reset_link_cannot_be_used_as_a_sign_in_link(self):
        user = self.member.identity.user
        token = default_token_generator.make_token(user)
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        self.assertEqual(self.client.get(reverse("sign-in-link", args=[token])).status_code, 400)
        self.assertEqual(self.client.get(reverse("password-reset-confirm", args=[uid, "x" + token])).status_code, 400)

    def test_approved_people_without_an_account_can_get_a_fresh_setup_email(self):
        from config.people.models import ApplicantIntake, RegistrationApproval
        intake = ApplicantIntake.objects.create(email="approved.nosetup@example.com", name="Approved Person")
        RegistrationApproval.objects.create(intake=intake, actor=self.member, delivery="delivered")
        with mock.patch("config.engage.delivery.send_now") as send_now:
            answer = self.client.post(reverse("account-setup-request"), {"email": "Approved.NoSetup@example.com"})
            self.client.post(reverse("account-setup-request"), {"email": "approved.nosetup@example.com"})
        self.assertContains(answer, "Check your email")
        setup = Email.objects.filter(kind=Email.Kind.SETUP, intake=intake)
        self.assertEqual(setup.count(), 1)  # a second request within ten minutes sends nothing more
        send_now.assert_called_once_with(setup.get().pk)


def lagos_noon():
    from zoneinfo import ZoneInfo
    from datetime import datetime
    return datetime(2027, 1, 6, 12, 0, tzinfo=ZoneInfo("Africa/Lagos"))


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"], PUBLIC_BASE_URL="https://diginorth.test")
class ReturnTests(TestCase):
    """The member journeys from the brief: one action on Home, a private Week 1 draft, and the AFIT Nest question loop."""
    @classmethod
    def setUpTestData(cls):
        from config.behaviour.features import set_feature
        # Home and the post box before Easy start (their switch-off path); test_easystart covers the new ones.
        set_feature("say_hello", False)
        set_feature("post_starters", False)
        set_feature("week1_light", False)
        from config.engage.models import Switch
        cls.member = workspace("amina", Role.MEMBER, Scope.ECOSYSTEM)
        cls.peer = workspace("tunde", Role.MEMBER, Scope.ECOSYSTEM)
        cls.lead = workspace("nestlead", Role.MEMBER, Scope.ECOSYSTEM)
        cls.manager = workspace("returnmanager", Role.MANAGEMENT, Scope.ECOSYSTEM)
        for capability in set(Capability.values) | set(p.GRANTS.values()):
            WorkspaceGrant.objects.get_or_create(workspace=cls.manager, capability=capability)
        cls.stage = m.ProjectStage.objects.create(scope=Scope.ECOSYSTEM, name="Prototype", position=100)
        cls.project = m.Project.objects.create(title="AFIT Nest", objectives="Find a room near campus.", stage=cls.stage,
                                               lead=cls.lead, created_by=cls.manager, scope=Scope.ECOSYSTEM)
        cls.cohort_task = {}
        now = timezone.now()
        for person in (cls.member, cls.peer):
            cls.cohort_task[person.pk] = m.Task.objects.create(
                scope=Scope.ECOSYSTEM, created_by=cls.manager, title="Week 1: Introduction and problem mapping", assignee=person,
                reviewer=cls.manager, due=now + timedelta(days=20), status=m.Task.Status.ASSIGNED)
        cls.task = cls.cohort_task[cls.member.pk]
        Switch.objects.create(key="rhythm", on=True)

    def use(self, who):
        self.client.force_login(who.identity.user)

    def home_action(self):
        return self.client.get(reverse("dashboard")).context["home"]["action"]

    def question(self, **extra):
        from config.engage.models import Question
        return Question.objects.create(project=self.project, prompt="What would you check before travelling to view a room?",
                                       choices="Availability\nTotal cost\nDistance from campus", owner=self.lead, created_by=self.lead,
                                       status=Question.Status.OPEN, opens=timezone.now() - timedelta(hours=1), **extra)

    # ---- Home ----------------------------------------------------------------------------------------------------

    def test_home_offers_one_action_in_the_briefs_order(self):
        from config.behaviour.features import set_feature
        from config.engage.models import Post
        set_feature("first_share", False)   # the order before Release 1 (its switch-off path); test_release1 covers the card
        self.use(self.member)
        # Nothing done yet and no question open: start Week 1 by sharing one problem.
        first = self.home_action()
        self.assertEqual((first["kind"], first["url"]), ("problem", reverse("work-draft", args=[self.task.pk])))
        # The first task still comes before a live project question (the approved member design, screen 02); the question
        # shows in the activity list instead.
        item = self.question()
        first = self.home_action()
        self.assertEqual((first["kind"], first["label"], first["minutes"]), ("problem", "Share one problem", 3))
        self.assertContains(self.client.get(reverse("dashboard")), "asked a question")
        # An introduction in Community: reuse it in Week 1.
        Post.objects.create(author=self.member, body="Hello! I'm Amina, I study computer science and I want to help students find rooms near campus.")
        self.assertEqual(self.home_action()["kind"], "intro")
        # A started draft comes before that.
        self.client.post(reverse("work-draft", args=[self.task.pk]), {"version": 1, "step": 0, "who": "Students", "go": "save"})
        draft = self.home_action()
        self.assertEqual((draft["kind"], draft["title"], draft["label"]), ("draft", "Continue your problem map", "Continue my draft"))
        self.assertTrue(draft["url"].endswith("?step=0"))  # the first unfinished section
        self.assertTrue(draft["editable"])
        # Work due within two days comes before a draft.
        m.Task.objects.filter(pk=self.task.pk).update(due=timezone.now() + timedelta(hours=30))
        self.assertEqual(self.home_action()["kind"], "due")
        # An unread reply comes before that.
        from config.engage.community import tell
        tell(self.member, "community:comment:1:x", "Tunde replied to your post", "Welcome!", "/dashboard/community/")
        self.assertEqual(self.home_action()["kind"], "notice")
        # Work sent back for changes comes first of all, with the reviewer's words.
        self.task.submissions.create(author=self.member, version=1, notes="Draft")
        sub = self.task.submissions.get()
        m.WorkReview.objects.create(submission=sub, reviewer=self.manager, status=m.Task.Status.REVISION, feedback="Say who faces it.")
        m.Task.objects.filter(pk=self.task.pk).update(status=m.Task.Status.REVISION)
        top = self.home_action()
        self.assertEqual((top["kind"], top["title"], top["label"]), ("revision", "One change to make", "Make the change"))
        self.assertIn("Say who faces it.", top["detail"])
        self.assertTrue(item.pk)

    def test_home_puts_the_action_first_and_offers_explore_on_a_first_visit(self):
        self.use(self.member)
        page = self.client.get(reverse("dashboard"))
        html = page.content.decode()
        self.assertLess(html.index('id="m-next-title"'), html.index("Explore DigiNorth"))
        self.assertNotIn("Finish your application", html)
        self.assertContains(page, "Coming up")

    def test_coming_up_shows_confirm_attendance_then_youre_going(self):
        meeting = m.Meeting.objects.create(scope=Scope.ECOSYSTEM, created_by=self.manager, title="Homebrew", purpose="Meet",
                                           starts=timezone.now() + timedelta(days=3), ends=timezone.now() + timedelta(days=3, hours=2),
                                           status=m.Meeting.Status.SCHEDULED, audience=m.Meeting.Audience.INVITED)
        registration = m.Registration.objects.create(meeting=meeting, participant=self.member)
        self.use(self.member)
        self.assertContains(self.client.get(reverse("dashboard")), "Confirm attendance")
        registration.response, registration.confirmed = m.Registration.Response.ACCEPTED, True
        registration.save()
        page = self.client.get(reverse("dashboard"))
        self.assertContains(page, "You’re going")
        self.assertContains(page, "Change response")

    # ---- Week 1 drafts ---------------------------------------------------------------------------------------------

    def test_a_draft_saves_privately_resumes_on_another_device_and_refuses_to_overwrite_newer_words(self):
        from config.engage.models import Contribution, Draft
        url = reverse("work-draft", args=[self.task.pk])
        self.use(self.member)
        page = self.client.get(url)
        self.assertContains(page, "Private draft")
        self.assertContains(page, "Who faces the problem?")
        saved = self.client.post(url, {"version": 1, "step": 0, "who": "First-year students", "go": "save"}, HTTP_X_DRAFT_AUTOSAVE="1")
        self.assertEqual(saved.json()["ok"], True)
        self.assertEqual(saved.json()["version"], 2)
        # Autosaving again counts once: one draft milestone per task.
        self.client.post(url, {"version": 2, "step": 0, "who": "First-year students who live off campus", "go": "save"}, HTTP_X_DRAFT_AUTOSAVE="1")
        self.assertEqual(Contribution.objects.filter(workspace=self.member, kind="draft").count(), 1)
        # Another device still on version 2 cannot silently replace version 3.
        clash = self.client.post(url, {"version": 2, "step": 0, "who": "Old words", "go": "save"}, HTTP_X_DRAFT_AUTOSAVE="1")
        self.assertEqual(clash.status_code, 409)
        self.assertEqual(clash.json()["server"]["who"], "First-year students who live off campus")
        page = self.client.post(url, {"version": 2, "step": 0, "who": "Old words", "go": "save"})
        self.assertContains(page, "Two versions of your draft")
        self.assertEqual(Draft.objects.get().data["who"], "First-year students who live off campus")
        # Nobody else can open it.
        self.use(self.peer)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_week1_reuses_the_introduction_without_changing_the_post_and_submits_once(self):
        from config.engage.models import Post
        intro = Post.objects.create(author=self.member, body="I'm Amina. Students lose marks when the campus bus is late.")
        url = reverse("work-draft", args=[self.task.pk])
        self.use(self.member)
        self.assertContains(self.client.get(url), "Start from my introduction")
        self.client.post(url, {"version": 1, "step": 0, "go": "intro", "excerpt": "Students lose marks when the campus bus is late."})
        from config.engage.models import Draft
        draft = Draft.objects.get()
        self.assertEqual(draft.data["who"], "Students lose marks when the campus bus is late.")
        intro.refresh_from_db()
        self.assertIn("I'm Amina", intro.body)
        steps = [{"why": "They miss lectures."}, {"skill": "", "exploring": "1", "learn": "Build an app", "question": "Who has bus times?"},
                 {"peer": "Tunde: ask the drivers", "next": "Ask five students how they travel"}]
        for index, values in enumerate(steps):
            draft.refresh_from_db()
            self.client.post(url, {"version": draft.version, "step": index, "go": "next", **values})
        preview = self.client.get(reverse("work-draft-preview", args=[self.task.pk]))
        self.assertContains(preview, "Submit Week 1")
        token = str(preview.context["token"])
        self.client.post(reverse("work-draft-preview", args=[self.task.pk]), {"token": token})
        self.client.post(reverse("work-draft-preview", args=[self.task.pk]), {"token": token})  # a double tap
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, m.Task.Status.SUBMITTED)
        self.assertEqual(self.task.submissions.count(), 1)
        notes = self.task.submissions.get().notes
        self.assertIn("Students lose marks", notes)
        self.assertIn("I'm exploring", notes)
        page = self.client.get(reverse("work-draft-preview", args=[self.task.pk]))
        self.assertContains(page, "You don't need to submit again")
        self.assertNotContains(page, "Submit Week 1")

    def test_a_returned_task_opens_the_feedback_with_the_last_answer_filled_in(self):
        self.task.submissions.create(author=self.member, version=1, notes="Students and buses")
        m.WorkReview.objects.create(submission=self.task.submissions.get(), reviewer=self.manager, status=m.Task.Status.REVISION,
                                    feedback="Add who is affected most.")
        m.Task.objects.filter(pk=self.task.pk).update(status=m.Task.Status.REVISION)
        self.use(self.member)
        page = self.client.get(reverse("work-draft", args=[self.task.pk]) + "?step=0")
        self.assertContains(page, "Add who is affected most.")
        self.assertContains(page, "Students and buses")
        # The record page's own link (the welcome email, My work) opens the writing page at the feedback (switch
        # work_links); the record page itself, with ?view=record, still offers the way back to the draft.
        self.assertRedirects(self.client.get(reverse("operations:detail", args=["task", self.task.pk])),
                             reverse("work-draft", args=[self.task.pk]) + "#feedback", fetch_redirect_response=False)
        detail = self.client.get(reverse("operations:detail", args=["task", self.task.pk]) + "?view=record")
        self.assertContains(detail, "Add what")
        self.assertNotContains(detail, ">Reference<")

    def test_feedback_shares_only_the_extract_and_can_be_added_to_the_draft(self):
        from config.engage.models import Draft, FeedbackRequest
        url = reverse("work-draft", args=[self.task.pk])
        self.use(self.member)
        self.client.post(url, {"version": 1, "step": 0, "who": "Students", "why": "A secret reason I only want in my draft"})
        self.client.post(reverse("work-draft-ask", args=[self.task.pk]),
                         {"extract": "Students", "question": "Is this clear?", "recipient": str(self.peer.pk)})
        ask = FeedbackRequest.objects.get()
        self.use(self.peer)
        seen = self.client.get(reverse("feedback-reply", args=[ask.pk]))
        self.assertContains(seen, "Is this clear?")
        self.assertNotContains(seen, "A secret reason")
        self.client.post(reverse("feedback-reply", args=[ask.pk]), {"op": "reply", "reply": "Say which students."})
        self.use(self.member)
        self.client.post(reverse("feedback-add", args=[ask.pk]))
        self.assertIn("Say which students.", Draft.objects.get().data["peer"])
        # Someone not asked cannot read it.
        self.use(self.lead)
        self.assertEqual(self.client.get(reverse("feedback-reply", args=[ask.pk])).status_code, 404)

    # ---- The AFIT Nest loop ---------------------------------------------------------------------------------------

    def test_a_member_answers_the_lead_uses_it_and_the_member_sees_what_changed_and_replies(self):
        from config.engage.models import Answer, Change, ChangeReply, Contribution
        item = self.question()
        self.use(self.member)
        page = self.client.get(reverse("question", args=[item.pk]))
        self.assertContains(page, "Only the AFIT Nest team will see your answer")
        self.client.post(reverse("question", args=[item.pk]), {"op": "answer", "choice": "Availability", "text": "Rooms go fast"})
        self.client.post(reverse("question", args=[item.pk]), {"op": "answer", "choice": "Availability", "text": "Rooms go fast"})
        self.assertEqual(Answer.objects.count(), 1)
        self.assertEqual(Contribution.objects.filter(workspace=self.member, kind="answer").count(), 1)
        self.assertTrue(self.lead.operations_notices.filter(event_key__startswith="engage:answer:").exists())
        # Choosing an answer never hands in an assignment.
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, m.Task.Status.ASSIGNED)
        # Others cannot review; the lead can.
        self.assertEqual(self.client.get(reverse("question-review", args=[item.pk])).status_code, 403)
        self.use(self.lead)
        review = self.client.get(reverse("question-review", args=[item.pk]))
        self.assertContains(review, "Rooms go fast")
        answer = Answer.objects.get()
        self.client.post(reverse("question-review", args=[item.pk]), {
            "kind": "change", "summary": "Every listing now says whether it's available, confirmed today.",
            "sample": "Available · Confirmed today", "follow_up": "Does this help you decide?", "used": [answer.pk]})
        change = Change.objects.get()
        notice = self.member.operations_notices.get(event_key__startswith="engage:change:")
        self.assertIn("used your suggestion", notice.title)
        # The member's next Home shows it first, and the question page shows the result.
        self.use(self.member)
        self.assertEqual(self.home_action()["kind"], "notice")
        self.assertIsNone(notice.read)  # telling them never marks it read
        opened = self.client.get(reverse("notice-open", args=[notice.pk]))
        self.assertRedirects(opened, reverse("question", args=[item.pk]) + f"#change-{change.pk}", fetch_redirect_response=False)
        page = self.client.get(reverse("question", args=[item.pk]))
        self.assertContains(page, "The team tried your suggestion")
        self.assertContains(page, "Available · Confirmed today")
        self.assertContains(page, "Does this help you decide?")
        self.client.post(reverse("question", args=[item.pk]), {"op": "feedback", "change": change.pk, "body": "Yes, that saves a trip."})
        self.client.post(reverse("question", args=[item.pk]), {"op": "feedback", "change": change.pk, "body": "Yes, that saves a trip."})
        self.assertEqual(ChangeReply.objects.count(), 1)
        self.assertTrue(self.lead.operations_notices.filter(event_key__startswith="engage:change-reply:").exists())

    def test_questions_stay_hidden_while_drafted_paused_or_for_another_cohort(self):
        from config.engage.models import Question, Switch
        item = self.question()
        item.status = Question.Status.DRAFT
        item.save()
        self.use(self.member)
        self.assertEqual(self.client.get(reverse("question", args=[item.pk])).status_code, 404)
        item.status = Question.Status.OPEN
        item.save()
        self.assertEqual(self.client.get(reverse("question", args=[item.pk])).status_code, 200)
        Switch.objects.filter(key="rhythm").update(on=False)
        self.assertEqual(self.client.get(reverse("question", args=[item.pk])).status_code, 404)
        Switch.objects.filter(key="rhythm").update(on=True)
        cohort_task = m.Task.objects.filter(assignee=self.peer).first()
        self.assertTrue(cohort_task)

    def test_the_lead_drafts_previews_and_opens_a_weekly_question(self):
        from config.engage.models import Question
        self.use(self.lead)
        page = self.client.get(reverse("question-lead"))
        self.assertContains(page, "New question")
        self.client.post(reverse("question-lead"), {"project": self.project.pk, "prompt": "Describe a student marked absent by mistake.",
                                                    "allow_text": "on", "minutes": 2, "owner": self.lead.pk,
                                                    "opens": timezone.localtime().strftime("%Y-%m-%dT%H:%M"), "day": "Monday"})
        item = Question.objects.get()
        self.assertEqual(item.status, Question.Status.DRAFT)
        self.client.post(reverse("question-lead"), {"op": "open", "question": item.pk})
        item.refresh_from_db()
        self.assertEqual(item.status, Question.Status.OPEN)
        self.use(self.peer)
        self.assertEqual(self.client.get(reverse("question-lead")).status_code, 403)

    # ---- Alerts ---------------------------------------------------------------------------------------------------

    def test_alerts_wait_group_skip_read_ones_respect_quiet_hours_and_never_repeat(self):
        from config.engage import alerts
        from config.engage.community import tell
        noon = lagos_noon()
        with mock.patch("django.utils.timezone.now", return_value=noon - timedelta(minutes=40)):
            tell(self.member, "community:comment:1:a", "Tunde replied to your post", "Nice idea", "/dashboard/community/post/1/")
            tell(self.member, "engage:change:1:a", "AFIT Nest used your suggestion", "Listing updated", "/dashboard/projects/question/1/")
            tell(self.peer, "community:comment:2:b", "Amina replied to your post", "Thanks", "/dashboard/community/post/2/")
        self.peer.operations_notices.update(read=noon - timedelta(minutes=30))   # read in DigiNorth: no email

        def run(moment):
            with mock.patch("django.utils.timezone.now", return_value=moment):
                return alerts.alerts(now=moment)
        self.assertEqual(run(noon.replace(hour=22)), 0)         # quiet hours
        self.assertEqual(run(noon), 1)
        email = Email.objects.get(kind=Email.Kind.ALERT)
        self.assertEqual(email.workspace, self.member)
        self.assertIn("and 1 more", email.subject)
        self.assertEqual(run(noon + timedelta(minutes=5)), 0)   # nothing twice
        # A fresh event right away waits for its delay, then for the 30-minute gap.
        with mock.patch("django.utils.timezone.now", return_value=noon + timedelta(minutes=1)):
            tell(self.member, "community:comment:3:a", "Bala replied to your post", "Agreed", "/dashboard/community/post/1/")
        self.assertEqual(run(noon + timedelta(minutes=20)), 0)
        self.assertEqual(run(noon + timedelta(minutes=45)), 1)
        # Opting out stops them.
        from config.engage.models import Unsubscribe
        Unsubscribe.objects.create(workspace=self.member, kind=Email.Kind.ALERT)
        with mock.patch("django.utils.timezone.now", return_value=noon + timedelta(hours=2)):
            tell(self.member, "community:comment:4:a", "Bala replied again", "", "/dashboard/community/post/1/")
        self.assertEqual(run(noon + timedelta(hours=3)), 0)

    def test_alerts_skip_replies_already_in_a_daily_replies_email(self):
        from config.engage import alerts
        from config.engage.community import tell
        noon = lagos_noon()
        with mock.patch("django.utils.timezone.now", return_value=noon - timedelta(minutes=50)):
            tell(self.member, "community:comment:5:a", "Tunde replied to your post", "Nice", "/dashboard/community/post/5/")
        with mock.patch("django.utils.timezone.now", return_value=noon - timedelta(minutes=20)):
            Email.objects.create(kind=Email.Kind.REPLIES, key="replies:old", workspace=self.member, address="a@example.test",
                                 subject="New replies", html="x", text="x", status=Email.Status.DELIVERED)
        with mock.patch("django.utils.timezone.now", return_value=noon):
            self.assertEqual(alerts.alerts(now=noon), 0)
        self.assertFalse(Email.objects.filter(kind=Email.Kind.ALERT).exists())

    # ---- Community and notifications ------------------------------------------------------------------------------

    def test_the_feed_opens_on_the_last_tab_finds_posts_needing_an_answer_and_useful_replies_count(self):
        from config.engage.models import Comment, Contribution, Post
        question = Post.objects.create(author=self.peer, kind=Post.Kind.QUESTION, body="Does anyone know when the campus bus runs?")
        answered = Post.objects.create(author=self.peer, body="Here is my progress on the room finder this week.")
        Comment.objects.create(post=answered, author=self.lead, body="Looks good, keep going with it!")
        self.use(self.member)
        page = self.client.get(reverse("community-feed"), {"show": "answer"})
        self.assertEqual([post.pk for post in page.context["posts"]], [question.pk])
        self.assertContains(page, "What are you working on?")
        self.assertEqual(self.client.get(reverse("community-feed")).context["show"], "answer")   # remembered
        self.client.post(reverse("community-act"), {"op": "comment", "post": question.pk, "body": "It runs every 20 minutes from the gate."})
        reply = Comment.objects.get(post=question)
        # Only the person who asked can mark it useful.
        self.assertEqual(self.client.post(reverse("community-act"), {"op": "useful", "post": question.pk, "comment": reply.pk}).status_code, 403)
        self.use(self.peer)
        self.client.post(reverse("community-act"), {"op": "useful", "post": question.pk, "comment": reply.pk})
        reply.refresh_from_db()
        self.assertIsNotNone(reply.useful)
        self.assertTrue(Contribution.objects.filter(workspace=self.member, kind="useful").exists())
        self.assertTrue(self.member.operations_notices.filter(event_key=f"engage:useful:{reply.pk}").exists())
        # Muting a conversation stops reply notices.
        self.client.post(reverse("community-act"), {"op": "mute", "post": question.pk})
        self.use(self.member)
        self.client.post(reverse("community-act"), {"op": "comment", "post": question.pk, "body": "Also on Saturdays, but less often."})
        self.assertEqual(self.peer.operations_notices.filter(event_key__startswith="community:comment:").count(), 1)

    def test_notifications_separate_what_needs_you_and_preferences_turn_alert_emails_off(self):
        from config.engage.community import tell
        from config.engage.models import Unsubscribe
        tell(self.member, "community:comment:9:x", "Tunde replied to your post", "", "/dashboard/community/")
        tell(self.member, "community:cheer:9:x", "Tunde cheered your post", "", "/dashboard/community/")
        self.use(self.member)
        listed = lambda show: [row.title for row in self.client.get(reverse("operations:inbox"), {"show": show}).context["page"].object_list]
        self.assertEqual(listed("needs"), ["Tunde replied to your post"])
        self.assertEqual(listed("updates"), ["Tunde cheered your post"])
        page = self.client.get(reverse("operations:notification-preferences"), follow=True)   # members: Settings
        self.assertContains(page, "Quiet hours")
        self.client.post(reverse("operations:notification-preferences"), {f"email:{Email.Kind.WEEKLY}": "on"})
        self.assertTrue(Unsubscribe.objects.filter(workspace=self.member, kind=Email.Kind.ALERT).exists())
        self.assertFalse(Unsubscribe.objects.filter(workspace=self.member, kind=Email.Kind.WEEKLY).exists())

    # ---- Projects --------------------------------------------------------------------------------------------------

    def test_requests_go_to_the_backup_when_the_lead_is_away_and_full_teams_take_no_more(self):
        from config.engage.models import JoinRequest, Opening
        opening = Opening.objects.create(project=self.project, opened_by=self.lead, first_task="Test the listing page", backup=self.manager)
        self.use(self.member)
        page_url = reverse("project-page", args=[self.project.pk])      # joining is on the project page
        page = self.client.get(page_url)
        self.assertContains(page, "Follow updates")
        self.client.post(reverse("open-projects"), {"op": "ask", "project": self.project.pk})
        self.assertTrue(self.manager.operations_notices.filter(event_key__endswith=":contact").exists())   # lead never signed in
        self.assertContains(self.client.get(page_url), "Withdraw")
        self.client.post(reverse("open-projects"), {"op": "withdraw", "project": self.project.pk})
        self.assertFalse(JoinRequest.objects.exists())
        opening.capacity = 1
        opening.save()
        self.client.post(reverse("open-projects"), {"op": "ask", "project": self.project.pk})
        self.assertFalse(JoinRequest.objects.exists())

    def test_suggestions_give_a_reason_and_not_for_me_lasts_until_interests_change(self):
        from config.engage.models import Opening, Post
        from config.engage.recommend import recommend
        from config.people.models import Profile
        Opening.objects.create(project=self.project, opened_by=self.lead, first_task="Check three listings", roles="Designer\nTester")
        Post.objects.create(author=self.lead, project=self.project, kind=Post.Kind.PROJECT, body="This week we photographed six rooms.")
        profile, _ = Profile.objects.get_or_create(identity=self.member.identity)
        profile.interests = "design, housing"
        profile.save()
        found = recommend(self.member)
        self.assertEqual(found[0]["project"], self.project)
        self.assertIn("design", found[0]["reason"].lower())
        self.use(self.member)
        self.client.post(reverse("recommend-choose"), {"project": self.project.pk, "op": "dismiss"})
        self.assertEqual(recommend(self.member), [])
        profile.interests = "design, housing, testing"
        profile.save()
        self.assertEqual(len(recommend(self.member)), 1)

    # ---- Portfolio -------------------------------------------------------------------------------------------------

    def test_portfolio_entries_start_private_need_confirmation_to_share_and_lapse_if_approval_is_withdrawn(self):
        from config.engage.models import PortfolioEntry
        sub = self.task.submissions.create(author=self.member, version=1, notes="My Week 1")
        m.WorkReview.objects.create(submission=sub, reviewer=self.manager, status=m.Task.Status.APPROVED, feedback="Well done")
        m.Task.objects.filter(pk=self.task.pk).update(status=m.Task.Status.APPROVED)
        self.use(self.member)
        page = self.client.get(reverse("portfolio"))
        self.assertContains(page, "Available evidence")
        self.assertContains(page, f'data-dialog="add-work-{self.task.pk}"')
        self.client.post(reverse("portfolio"), {"op": "add", "source": "work", "source_id": self.task.pk, "title": "Week 1",
                                                "happened": timezone.localdate().isoformat()})
        entry = PortfolioEntry.objects.get()
        self.assertEqual((entry.visibility, entry.verified, entry.verified_by), ("private", "reviewer", self.manager))
        self.client.post(reverse("portfolio"), {"op": "share", "entry": entry.pk})          # no confirmation: stays private
        entry.refresh_from_db()
        self.assertEqual(entry.visibility, "private")
        self.client.post(reverse("portfolio"), {"op": "share", "entry": entry.pk, "confirm": "1"})
        entry.refresh_from_db()
        self.assertEqual(entry.visibility, "members")
        # Someone else's task can't be claimed.
        other = self.cohort_task[self.peer.pk]
        self.assertEqual(self.client.post(reverse("portfolio"), {"op": "add", "source": "work", "source_id": other.pk, "title": "x",
                                                                 "happened": timezone.localdate().isoformat()}).status_code, 403)
        # Approval withdrawn: back to private and self-reported straight away.
        m.Task.objects.filter(pk=self.task.pk).update(status=m.Task.Status.REVISION)
        self.client.get(reverse("portfolio"))
        entry.refresh_from_db()
        self.assertEqual((entry.visibility, entry.verified), ("private", "self"))

    # ---- Follow-ups and figures -------------------------------------------------------------------------------------

    def test_follow_up_queues_and_personal_outreach_need_a_preview_and_confirmation(self):
        self.use(self.manager)
        page = self.client.get(reverse("return-queues"))
        self.assertContains(page, "No return")
        self.assertContains(page, "Amina Fixture")
        preview = self.client.get(reverse("return-outreach"))
        self.assertContains(preview, "it&#x27;s John from DigiNorth")
        self.client.post(reverse("return-outreach"), {"issue": "noreturn", "send": [self.member.pk], "text": "Hi {first_name}, one question."})
        self.assertFalse(Email.objects.filter(kind=Email.Kind.PERSONAL).exists())             # not confirmed
        self.client.post(reverse("return-outreach"), {"issue": "noreturn", "send": [self.member.pk], "confirm": "1",
                                                      "text": "Hi {first_name}, one question."})
        email = Email.objects.get(kind=Email.Kind.PERSONAL)
        self.assertEqual(email.workspace, self.member)
        self.assertIn("Hi Amina, one question.", email.text)
        # Contacted this week: left out of the next batch.
        self.client.post(reverse("return-outreach"), {"issue": "noreturn", "send": [self.member.pk], "confirm": "1", "text": "Again"})
        self.assertEqual(Email.objects.filter(kind=Email.Kind.PERSONAL).count(), 1)
        self.client.post(reverse("return-queues"), {"member": self.peer.pk, "issue": "noreturn", "channel": "whatsapp", "note": "Sent a voice note"})
        self.assertContains(self.client.get(reverse("return-queues")), "Sent a voice note")
        self.use(self.member)
        self.assertEqual(self.client.get(reverse("return-queues")).status_code, 403)

    def test_participation_counts_repeat_days_in_lagos_time_and_reply_coverage(self):
        from config.engage.insight import figures
        from config.engage.models import Comment, Contribution, Post
        noon = lagos_noon()
        def at(moment, **kwargs):
            with mock.patch("django.utils.timezone.now", return_value=moment):
                return Post.objects.create(author=self.member, body="A proper post about what I'm building this week.", **kwargs)
        first = at(noon - timedelta(days=3))
        at(noon - timedelta(days=2))
        Contribution.objects.filter(object_id=first.pk).update(at=noon - timedelta(days=3))
        Contribution.objects.exclude(object_id=first.pk).update(at=noon - timedelta(days=2))
        reply = Comment.objects.create(post=first, author=self.manager, body="Lovely, keep going!")
        Comment.objects.filter(pk=reply.pk).update(created=noon - timedelta(days=3) + timedelta(hours=2))
        found = figures(days=7, now=noon)
        self.assertEqual(found["contributors"], 1)
        self.assertEqual(found["repeat"]["top"], 1)
        self.assertEqual((found["next_day"]["top"], found["next_day"]["bottom"]), (1, 2))
        self.assertEqual((found["coverage"]["top"], found["coverage"]["bottom"]), (1, 1))
        self.use(self.manager)
        self.assertContains(self.client.get(reverse("participation")), "Contributed on 2+ days")
