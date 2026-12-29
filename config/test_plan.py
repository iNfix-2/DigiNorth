"""The "What we can do" plan (28 Dec): each change behind its own switch, tested with it on here. The switch-off paths are
the older tests (test_release1, test_easystart, test_week1_help, test_member_design, test_community, mobile.tests),
which turn these switches off."""
from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from config.accounts.models import Role, Scope
from config.behaviour.features import NATIVE_CLIENT, set_feature
from config.behaviour.models import Event
from config.dashboard.member_home import first_steps, hello_text, pick
from config.engage import community
from config.engage.drafts import WEEK1_LIGHT, WEEK1_NEXT, progress, steps_of
from config.engage.models import Challenge, Draft, FirstStep, Post
from config.operations import models as om, policies as p
from config.people import models as m
from config.test_people import workspace


class PlanBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.member = workspace("amina", Role.MEMBER, Scope.ECOSYSTEM)
        cls.peer = workspace("bello", Role.MEMBER, Scope.ECOSYSTEM)
        cls.manager = workspace("planmanager", Role.MANAGEMENT, Scope.ECOSYSTEM)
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

    def home(self):
        return self.client.get(reverse("dashboard"))

    def save_first(self, **values):
        return self.client.post(reverse("first-step"), {"light": "1", **values})


class FirstWinTests(PlanBase):
    """Fix 1: every first visit ends with a small saved win."""

    def test_the_first_card_is_private_and_comes_before_the_hello(self):
        self.use(self.member)
        page = self.home()
        act = page.context["home"]["action"]
        self.assertEqual((act["kind"], act["label"]), ("first-light", "Save it, only for me"))
        self.assertContains(page, "Only you can see it until you choose to share it.")
        self.assertContains(page, 'data-text="Students who "')   # the sentence starts
        self.assertContains(page, 'value="Farming and food"')     # the area chips
        self.assertNotContains(page, 'name="audience" value="community"')   # nothing can go public from this card
        firsts = page.context["home"]["firsts"]
        self.assertEqual([row["title"] for row in firsts["rows"]], ["You joined DigiNorth", "Note one problem you’ve noticed",
                                                                    "Say hello in one line", "Get a reply from someone", "Hand in Week 1"])
        self.assertEqual((firsts["done"], firsts["total"]), (1, 5))
        self.assertTrue(Event.objects.filter(kind="first_card_shown", workspace=self.member, detail="light").exists())
        self.assertFalse(Post.objects.exists())

    def test_one_sentence_saves_privately_into_week1_and_offers_the_hello(self):
        self.use(self.member)
        response = self.save_first(area="Transport", who="Students who live off campus miss lectures when the bus is late")
        self.assertRedirects(response, reverse("dashboard"), fetch_redirect_response=False)
        step = FirstStep.objects.get(workspace=self.member)
        self.assertEqual((step.audience, step.post), (FirstStep.Audience.PRIVATE, None))
        draft = Draft.objects.get(task=self.task, author=self.member)
        self.assertEqual((draft.data["who"], draft.data["area"]), ("Students who live off campus miss lectures when the bus is late", "Transport"))
        self.assertNotIn("why", draft.data)
        self.assertEqual(progress(draft), (1, 3))
        self.assertFalse(Post.objects.exists())
        page = self.home()
        self.assertContains(page, "Saved. That&#x27;s the first part of your Week 1.")
        act = page.context["home"]["action"]
        self.assertEqual(act["kind"], "first-saved")
        self.assertEqual(act["text"], hello_text(self.member) + " A problem I've noticed: Students who live off campus miss "
                                                                "lectures when the bus is late.")
        self.assertContains(page, 'name="first_step" value="1"')
        self.assertEqual(page.context["home"]["firsts"]["done"], 2)

    def test_a_sentence_start_alone_is_not_saved(self):
        self.use(self.member)
        self.save_first(area="Transport", who="Students who")
        self.assertFalse(FirstStep.objects.exists())
        self.assertFalse(Draft.objects.filter(author=self.member).exclude(data={}).exists())

    def test_sharing_it_as_a_hello_posts_what_they_saw_and_shares_the_step(self):
        self.use(self.member)
        self.save_first(who="Students who live off campus miss lectures")
        body = pick(self.member)["text"] + " Edited by me."
        self.client.post(reverse("community-feed"), {"body": body, "kind": "update", "starter": "hello", "first_step": "1",
                                                      "back": reverse("dashboard")})
        post = Post.objects.get(author=self.member)
        self.assertEqual(post.body, body)
        step = FirstStep.objects.get(workspace=self.member)
        self.assertEqual((step.audience, step.post), (FirstStep.Audience.COMMUNITY, post))
        self.assertTrue(Event.objects.filter(kind="first_step_shared", workspace=self.member).exists())
        self.assertNotIn(pick(self.member)["kind"], ("first-saved", "first-light", "hello"))

    def test_keep_it_private_moves_on_to_week1(self):
        self.use(self.member)
        self.save_first(who="Students who live off campus miss lectures")
        self.client.post(reverse("first-step"), {"do": "keep"})
        act = pick(self.member)
        self.assertEqual(act["kind"], "draft")
        self.assertIn("?step=1", act["url"])
        self.assertFalse(Post.objects.exists())

    def test_not_now_waits_for_the_next_visit_and_ends_after_twice(self):
        self.use(self.member)
        self.client.post(reverse("first-step"), {"do": "skip"})
        self.assertEqual(pick(self.member)["kind"], "hello")   # this visit: the card steps aside
        later = timezone.now() + timedelta(hours=2)
        self.assertEqual(pick(self.member, now=later)["kind"], "first-light")   # the next visit: once more
        with patch("django.utils.timezone.now", return_value=later):
            self.client.post(reverse("first-step"), {"do": "skip"})
        self.assertNotEqual(pick(self.member, now=later + timedelta(days=3))["kind"], "first-light")
        self.assertEqual(Event.objects.filter(kind="first_skip").count(), 2)

    def test_the_phone_app_keeps_its_own_first_step(self):
        native = NATIVE_CLIENT.set(True)
        try:
            self.assertEqual(pick(self.member)["kind"], "first-share")   # the app's own two-field first step
            self.assertEqual(steps_of(Draft(form="week1")), WEEK1_LIGHT)
        finally:
            NATIVE_CLIENT.reset(native)

    def test_switched_off_home_is_as_before(self):
        set_feature("first_win", False)
        self.assertEqual(pick(self.member)["kind"], "hello")
        self.assertEqual(first_steps(self.member)["rows"][0]["title"], "Say hello in one line")


class Week1NextTests(PlanBase):
    """Fix 2: Week 1 that nobody gets stuck in."""

    def write_two_parts(self):
        self.use(self.member)
        url = reverse("work-draft", args=[self.task.pk])
        self.client.get(url)
        for index, values in enumerate([{"area": "Transport", "who": "Students who miss the bus"},
                                        {"learn": "Build an app", "exploring": "1"}]):
            draft = Draft.objects.get(task=self.task, author=self.member)
            self.client.post(url, {"version": draft.version, "step": index, "go": "next", **values})
        return url

    def test_part3_is_your_next_step_with_feedback_folded(self):
        url = self.write_two_parts()
        draft = Draft.objects.get(task=self.task, author=self.member)
        self.assertEqual(steps_of(draft), WEEK1_NEXT)
        self.assertEqual(progress(draft), (2, 3))
        act = pick(self.member)
        self.assertEqual((act["title"], act["detail"]), ("One sentence left in your Week 1",
                                                         "Part 3 only needs your next step: one sentence, then hand it in."))
        page = self.client.get(url + "?step=2")
        self.assertContains(page, "<h2>Your next step</h2>", html=True)
        self.assertContains(page, "One sentence is enough to hand in.")
        self.assertContains(page, "What will you try this week?")
        self.assertContains(page, "Add feedback you’ve had, or ask for it (optional)")
        html = page.content.decode()
        self.assertLess(html.index('name="next"'), html.index('id="add-feedback"'))
        self.assertLess(html.index('id="add-feedback"'), html.index('name="peer"'))
        self.assertNotIn('id="add-feedback" open', html)
        sections = self.home().context["home"]["progress"]["sections"]
        self.assertEqual(sections[2]["title"], "Your next step")

    def test_one_sentence_hands_it_in_and_says_what_they_did(self):
        url = self.write_two_parts()
        draft = Draft.objects.get(task=self.task, author=self.member)
        self.client.post(url, {"version": draft.version, "step": 2, "go": "preview", "next": "This week I'll ask five students"})
        preview = self.client.get(reverse("work-draft-preview", args=[self.task.pk]))
        response = self.client.post(reverse("work-draft-preview", args=[self.task.pk]), {"token": str(preview.context["token"])}, follow=True)
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, om.Task.Status.SUBMITTED)
        self.assertContains(response, "Handed in. That&#x27;s your first piece of work on DigiNorth.")

    def test_feedback_already_written_opens_the_fold(self):
        url = self.write_two_parts()
        draft = Draft.objects.get(task=self.task, author=self.member)
        self.client.post(url, {"version": draft.version, "step": 2, "go": "exit", "peer": "Tunde: ask the drivers"})
        self.assertContains(self.client.get(url + "?step=2"), 'id="add-feedback" open')


class ChallengeStartTests(PlanBase):
    """Fix 6a: challenge pages that start the challenge, and no bell notice for everyone."""

    def challenge(self, title="Map one problem"):
        now = timezone.now()
        return Challenge.objects.create(title=title, brief="One problem you see.", starts=now - timedelta(hours=1),
                                        ends=now + timedelta(days=6), created_by=self.manager)

    def test_a_new_challenge_is_announced_without_a_notice_for_everyone(self):
        item = self.challenge("Pick a project")
        self.assertEqual(community.announce(item), 1)
        item.refresh_from_db()
        self.assertIsNotNone(item.announced)
        self.assertFalse(om.Notice.objects.filter(event_key=f"community:challenge:{item.pk}").exists())

    def test_the_page_shows_the_true_count_and_the_first_step_box(self):
        item = self.challenge()
        self.use(self.member)
        page = self.client.get(reverse("challenge", args=[item.pk]))
        self.assertContains(page, "Nobody has taken part yet. Yours can be the first.")
        self.assertContains(page, "About 2 minutes")
        self.assertContains(page, 'data-text="Students who "')
        self.assertContains(page, 'value="save-only"')
        Post.objects.create(author=self.peer, kind=Post.Kind.UPDATE, body="Mine", challenge=item)
        self.assertContains(self.client.get(reverse("challenge", args=[item.pk])), "1 member has taken part so far.")

    def test_an_entry_becomes_their_first_step_and_part1(self):
        item = self.challenge()
        self.use(self.member)
        self.client.post(reverse("challenge", args=[item.pk]), {"body": "Farmers who lose crops to pests", "area": "Farming and food",
                                                                 "kind": "update"})
        post = Post.objects.get(author=self.member, challenge=item)
        step = FirstStep.objects.get(workspace=self.member)
        self.assertEqual((step.audience, step.post), (FirstStep.Audience.COMMUNITY, post))
        draft = Draft.objects.get(task=self.task, author=self.member)
        self.assertEqual((draft.data["who"], draft.data["area"]), ("Farmers who lose crops to pests", "Farming and food"))

    def test_save_only_keeps_it_private_and_makes_no_entry(self):
        item = self.challenge()
        self.use(self.member)
        self.client.post(reverse("challenge", args=[item.pk]), {"body": "Farmers who lose crops to pests", "do": "save-only"})
        self.assertFalse(Post.objects.filter(challenge=item).exists())
        self.assertEqual(FirstStep.objects.get(workspace=self.member).audience, FirstStep.Audience.PRIVATE)
        # Their saved step is then ready to share as their entry.
        page = self.client.get(reverse("challenge", args=[item.pk]))
        self.assertContains(page, "Your first step, ready to share.")
        self.assertContains(page, "Farmers who lose crops to pests</textarea>")
        self.assertNotContains(page, 'value="save-only"')


class KindReviewTests(PlanBase):
    """Returned work reads as 'One change to make' (on by default since the Work fixes; off gives the old wording)."""

    def returned(self):
        submission = self.task.submissions.create(author=self.member, version=1, notes="Draft")
        om.WorkReview.objects.create(submission=submission, reviewer=self.manager, status=om.Task.Status.REVISION,
                                     feedback="Add one specific example.")
        om.Task.objects.filter(pk=self.task.pk).update(status=om.Task.Status.REVISION)

    def test_kind_by_default_and_old_wording_when_off(self):
        self.returned()
        set_feature("kind_review", False)
        self.assertEqual(pick(self.member)["title"], "Add what’s missing")
        set_feature("kind_review", True)
        act = pick(self.member)
        self.assertEqual((act["title"], act["label"], act["detail"]), ("One change to make", "Make the change", "Add one specific example."))
        self.use(self.member)
        page = self.client.get(reverse("work-draft", args=[self.task.pk]))
        self.assertContains(page, "<b>One change to make</b>", html=True)
        self.assertContains(page, "Everything else you wrote is saved.")


class RequestFollowupTests(PlanBase):
    """Fix 3: every request gets an answer, or a clear next step. Reminder at 2 days, the team at 4 days."""

    def setUp(self):
        from config.engage.models import Switch
        set_feature("request_followup", True)
        Switch.objects.filter(key="request_followup").update(changed=timezone.now() - timedelta(days=10))
        stage = om.ProjectStage.objects.create(scope=Scope.ECOSYSTEM, name="Prototype", position=100)
        self.project = om.Project.objects.create(title="Bus times", objectives="Tell students when the bus comes.", stage=stage,
                                                 lead=self.peer, created_by=self.manager, scope=Scope.ECOSYSTEM)

    def aged(self, row, days, field="created"):
        type(row).objects.filter(pk=row.pk).update(**{field: timezone.now() - timedelta(days=days)})
        row.refresh_from_db()
        return row

    def keys(self, who):
        return set(om.Notice.objects.filter(workspace=who, event_key__startswith="engage:").values_list("event_key", flat=True))

    def run_job(self):
        from config.engage.answers import run
        return run()

    def join(self, days, **extra):
        from config.engage.models import JoinRequest
        return self.aged(JoinRequest.objects.create(project=self.project, member=self.member, message="I take that bus.", **extra), days)

    def test_a_join_request_is_left_alone_for_two_days(self):
        self.join(1)
        self.assertEqual(self.run_job(), 0)
        self.assertEqual(self.keys(self.peer), set())

    def test_the_lead_is_reminded_once_after_two_days(self):
        row = self.join(2.1)
        self.assertEqual(self.run_job(), 1)
        self.assertEqual(self.keys(self.peer), {f"engage:join-reminder:{row.pk}"})
        self.assertEqual(self.run_job(), 0)   # never twice
        self.assertEqual(self.keys(self.manager), set())
        self.assertEqual(self.keys(self.member), set())

    def test_after_four_days_the_team_is_told_and_so_is_the_member(self):
        row = self.join(4.1)
        self.run_job()
        self.assertIn(f"engage:join-handover:{row.pk}:{self.manager.pk}", self.keys(self.manager))
        notice = om.Notice.objects.get(workspace=self.member, event_key=f"engage:join-waiting:{row.pk}")
        self.assertEqual(notice.title, "Bello Fixture hasn't been able to answer yet")
        self.assertIn("the DigiNorth team is looking at your request to join Bus times", notice.body)
        self.assertEqual(self.run_job(), 0)

    def test_decided_requests_and_requests_from_before_the_switch_are_left_alone(self):
        from config.engage.models import Switch
        row = self.join(5)
        row.decided = timezone.now()
        row.save()
        self.assertEqual(self.run_job(), 0)
        row.decided = None
        row.save()
        Switch.objects.filter(key="request_followup").update(changed=timezone.now() - timedelta(days=1))
        self.assertEqual(self.run_job(), 0)

    def test_an_invitation_gets_one_reminder_and_no_handover(self):
        row = self.join(6, invited_by=self.peer)
        self.run_job()
        self.assertEqual(self.keys(self.member), {f"engage:join-invite-reminder:{row.pk}"})
        self.assertEqual(self.keys(self.manager), set())

    def test_a_mentor_match_is_followed_up_the_same_way(self):
        from config.learning.models import Mentorship, MentorshipRequest
        ask = MentorshipRequest.objects.create(learner=self.member, goal="Learn to test a web app.")
        match = self.aged(Mentorship.objects.create(request=ask, mentor=self.peer, learner=self.member, proposed_by=self.manager), 2.5, "proposed")
        self.run_job()
        self.assertEqual(self.keys(self.peer), {f"engage:learn-match-reminder:{match.pk}"})
        self.assertEqual(self.keys(self.manager), set())
        self.aged(match, 4.5, "proposed")
        self.run_job()
        self.assertIn(f"engage:learn-match-handover:{match.pk}:{self.manager.pk}", self.keys(self.manager))
        self.assertEqual(self.keys(self.member), {f"engage:learn-match-waiting:{match.pk}"})

    def feedback(self, days, recipient):
        from config.engage.models import FeedbackRequest
        draft = Draft.objects.create(task=self.task, author=self.member, form="week1", data={"who": "Students"})
        return self.aged(FeedbackRequest.objects.create(draft=draft, extract="Students", question="Is this clear?", recipient=recipient,
                                                        history=[{"to": recipient.pk if recipient else None}]), days)

    def test_a_feedback_request_goes_to_a_facilitator_after_four_days(self):
        from config.engage.models import FeedbackRequest
        row = self.feedback(2.5, self.peer)
        self.run_job()
        self.assertEqual(self.keys(self.peer), {f"engage:feedback-reminder:{row.pk}:{self.peer.pk}"})
        self.aged(row, 4.5)
        self.run_job()
        row.refresh_from_db()
        self.assertEqual(row.state, FeedbackRequest.State.HELP)
        self.assertIn(f"engage:feedback-handover:{row.pk}:{self.manager.pk}", self.keys(self.manager))   # the task's reviewer
        self.assertEqual(self.keys(self.peer), {f"engage:feedback-reminder:{row.pk}:{self.peer.pk}"})   # not asked again
        told = om.Notice.objects.get(workspace=self.member, event_key=f"engage:feedback-waiting:{row.pk}")
        self.assertIn("You can still hand in without waiting.", told.body)
        self.assertEqual(self.run_job(), 0)

    def test_cant_help_now_reaches_the_facilitators(self):
        from config.engage.models import FeedbackRequest
        row = self.feedback(0, self.peer)
        self.use(self.peer)
        self.client.post(reverse("feedback-reply", args=[row.pk]), {"op": "help"})
        row.refresh_from_db()
        self.assertEqual(row.state, FeedbackRequest.State.HELP)
        notice = om.Notice.objects.get(workspace=self.manager, event_key__startswith=f"engage:feedback:{row.pk}:")
        self.assertEqual(notice.title, "Amina Fixture would like feedback: who could help?")

    def test_home_says_who_they_are_waiting_on(self):
        self.join(1)
        self.use(self.member)
        page = self.home()
        self.assertContains(page, "Waiting on")
        self.assertContains(page, "<strong>Bello Fixture</strong> for an answer about joining Bus times", html=False)
        self.join_aged = self.aged(self.project.join_requests.get(), 4.5)
        rows = self.home().context["home"]["waiting"]
        self.assertEqual(rows[0]["who"], "the DigiNorth team")

    def test_switched_off_nothing_is_sent_or_shown(self):
        set_feature("request_followup", False)
        self.join(5)
        self.assertEqual(self.run_job(), 0)
        self.use(self.member)
        self.assertNotContains(self.home(), "Waiting on")


class ReplyStartersTests(PlanBase):
    """Fix 4: tap-to-start sentences under the reply box. A start alone is never posted."""

    def setUp(self):
        self.post = Post.objects.create(author=self.peer, body="Hello, I study electrical engineering.")
        self.url = reverse("community-post", args=[self.post.pk])

    def reply(self, body):
        return self.client.post(reverse("community-act"), {"op": "comment", "post": self.post.pk, "body": body, "next": self.url}, follow=True)

    def test_off_by_default(self):
        self.use(self.member)
        self.assertNotContains(self.client.get(self.url), "data-reply-starters")

    def test_the_starts_show_and_a_start_alone_is_refused(self):
        from config.engage.models import Comment
        set_feature("reply_starters", True)
        self.use(self.member)
        page = self.client.get(self.url)
        self.assertContains(page, 'data-text="Welcome! I’m also "')
        self.assertContains(page, "js/reply-starters.js")
        self.assertContains(self.reply("Welcome! I’m also"), "Finish the sentence in your own words, then post it.")
        self.assertFalse(Comment.objects.exists())
        self.assertContains(self.reply("Welcome! I’m also in engineering, at AFIT."), "Thanks. Bello Fixture will get a notice that you replied.")
        self.assertEqual(Comment.objects.get().body, "Welcome! I’m also in engineering, at AFIT.")


class RotaAnswerTests(PlanBase):
    """Fix 4: a person answers their own rota invitation on Home. Nobody counts as agreed until they tap Yes."""

    def setUp(self):
        from config.engage.models import Responder
        set_feature("rota_answer", True)
        self.row = Responder.objects.create(person=self.member, kind=Responder.Kind.BACKUP, weekdays="1",
                                            starts=timezone.localdate() - timedelta(days=1), status=Responder.Status.ASKED)

    def answer(self, **values):
        return self.client.post(reverse("rota-answer"), {"row": self.row.pk, **values}, follow=True)

    def test_the_invitation_shows_on_home_with_three_answers(self):
        self.use(self.member)
        page = self.home()
        self.assertContains(page, "Would you welcome new members on Tuesdays?")
        self.assertContains(page, "It takes about 10 minutes, and you can stop any time.")
        self.assertContains(page, "Yes, Tuesdays")
        self.assertContains(page, "Another day")
        self.assertContains(page, "No thanks")

    def test_yes_agrees_in_their_own_name_and_tells_the_team(self):
        from config.engage.models import Responder
        from config.people.models import AuditEvent
        self.use(self.member)
        page = self.answer(op="yes")
        self.assertContains(page, "Thank you. You’re welcoming new members on Tuesdays. You can stop any time.")
        self.row.refresh_from_db()
        self.assertEqual(self.row.status, Responder.Status.CONFIRMED)
        audit = AuditEvent.objects.get(action="responder_status", target=self.row.pk)
        self.assertEqual((audit.actor_id, audit.current["status"]), (self.member.pk, "confirmed"))
        self.assertTrue(om.Notice.objects.filter(workspace=self.manager, event_key__startswith=f"engage:rota-answer:{self.row.pk}:").exists())
        self.assertContains(self.home(), "You welcome new members on Tuesdays")

    def test_another_day_and_no_thanks(self):
        from config.engage.models import Responder
        self.use(self.member)
        self.answer(op="day", day="4")
        self.row.refresh_from_db()
        self.assertEqual((self.row.status, self.row.weekdays), (Responder.Status.CONFIRMED, "4"))
        self.row.status = Responder.Status.ASKED
        self.row.save()
        self.assertContains(self.answer(op="no"), "That’s fine. Nobody will ask you again.")
        self.row.refresh_from_db()
        self.assertEqual(self.row.status, Responder.Status.DECLINED)
        self.assertNotContains(self.home(), 'id="m-rota"')

    def test_away_passes_on_their_next_day_and_stop_ends_it(self):
        from config.engage.models import Responder, ResponderAway
        from config.engage.responders import next_duty
        self.row.status = Responder.Status.CONFIRMED
        self.row.save()
        self.use(self.member)
        self.answer(op="away")
        day = next_duty(self.row, timezone.localdate())
        self.assertTrue(ResponderAway.objects.filter(person=self.member, starts=day, ends=day).exists())
        self.assertContains(self.home(), "You said you’re away this Tuesday, so the rest of the rota has it.")
        self.answer(op="stop")
        self.row.refresh_from_db()
        self.assertEqual(self.row.status, Responder.Status.ENDED)

    def test_nobody_answers_for_someone_else_and_proposed_rows_stay_hidden(self):
        from config.engage.models import Responder
        self.use(self.peer)
        self.assertEqual(self.client.post(reverse("rota-answer"), {"row": self.row.pk, "op": "yes"}).status_code, 404)
        self.row.refresh_from_db()
        self.assertEqual(self.row.status, Responder.Status.ASKED)
        Responder.objects.filter(pk=self.row.pk).update(status=Responder.Status.PROPOSED)
        self.use(self.member)
        self.assertNotContains(self.home(), 'id="m-rota"')

    def test_switched_off_there_is_no_card_and_no_answer(self):
        set_feature("rota_answer", False)
        self.use(self.member)
        self.assertNotContains(self.home(), 'id="m-rota"')
        self.assertEqual(self.client.post(reverse("rota-answer"), {"row": self.row.pk, "op": "yes"}).status_code, 403)


class OnDutyTests(PlanBase):
    """Fix 4: someone agreed and on duty today sees the posts still waiting for a first reply, at the top of Community."""

    def setUp(self):
        from config.engage.models import Responder
        set_feature("rota_answer", True)
        today = timezone.localdate()
        self.row = Responder.objects.create(person=self.member, kind=Responder.Kind.BACKUP, weekdays=str(today.weekday()),
                                            starts=today, status=Responder.Status.CONFIRMED)

    def feed(self):
        self.use(self.member)
        return self.client.get(reverse("community-feed"))

    def test_on_duty_with_nobody_waiting(self):
        self.assertContains(self.feed(), "Nobody’s waiting. Thanks for being on today.")

    def test_a_post_with_no_reply_is_listed(self):
        Post.objects.create(author=self.peer, body="Hello, I study computer science.")
        self.assertContains(self.feed(), "<strong>Bello Fixture</strong> posted less than an hour ago and nobody has replied yet.")

    def test_not_on_duty_or_away_sees_no_list(self):
        from config.engage.models import ResponderAway
        today = timezone.localdate()
        ResponderAway.objects.create(person=self.member, starts=today, ends=today)
        self.assertNotContains(self.feed(), "Waiting for a first reply")


class ForYouTodayTests(PlanBase):
    """Fix 5: up to three real things that name this member, then the next step; the rest folds on a phone."""

    def setUp(self):
        from config.engage.models import Visit
        set_feature("for_you_today", True)
        Visit.objects.create(workspace=self.member, path="/dashboard/", started=timezone.now() - timedelta(days=2))
        stage = om.ProjectStage.objects.create(scope=Scope.ECOSYSTEM, name="Prototype", position=100)
        self.project = om.Project.objects.create(title="Bus times", objectives="Tell students when the bus comes.", stage=stage,
                                                 lead=self.member, created_by=self.manager, scope=Scope.ECOSYSTEM)

    def test_off_by_default(self):
        set_feature("for_you_today", False)
        self.use(self.member)
        page = self.home()
        self.assertNotContains(page, "For you today")
        self.assertNotContains(page, "data-home-fold")

    def test_nothing_new_says_so_and_folds_the_rest(self):
        self.use(self.member)
        page = self.home()
        self.assertContains(page, "For you today")
        self.assertContains(page, "Nothing new for you since")
        self.assertContains(page, "More on DigiNorth")
        self.assertContains(page, 'data-block="activity" data-more')
        self.assertContains(page, "js/home.js")

    def test_real_things_that_name_them_come_first(self):
        from config.engage.models import JoinRequest
        post = Post.objects.create(author=self.member, body="Where do I find a lab partner?")
        community.add_reply(post, self.peer, "Try the electronics group on Fridays.")
        JoinRequest.objects.create(project=self.project, member=self.peer, message="I take that bus every day.")
        self.use(self.member)
        home = self.home().context["home"]
        rows = home["for_you"]["rows"]
        reply = om.Notice.objects.get(workspace=self.member, event_key__startswith="community:comment:")
        self.assertEqual(home["action"]["url"], reverse("notice-open", args=[reply.pk]))   # the next step is the reply,
        self.assertEqual([(row["text"], row["label"], row["quote"]) for row in rows],     # so it isn't listed twice
                         [("Bello Fixture asked to join Bus times", "Answer", "I take that bus every day.")])
        reply.read = timezone.now()
        reply.save()
        # Read, it leaves both. A started Week 1 is offered once: as the next step here, so not in the list too.
        Draft.objects.create(task=self.task, author=self.member, form="week1", data={"who": "Students who miss the bus"})
        home = self.home().context["home"]
        self.assertTrue(home["action"]["url"].startswith(reverse("work-draft", args=[self.task.pk])))
        self.assertEqual([row["text"] for row in home["for_you"]["rows"]], ["Bello Fixture asked to join Bus times"])

    def test_a_first_visit_has_no_list(self):
        from config.engage.models import Visit
        Visit.objects.all().delete()
        self.use(self.member)
        self.assertIsNone(self.home().context["home"]["for_you"])

    def test_a_tap_records_only_the_block_name(self):
        self.use(self.member)
        self.assertEqual(self.client.post(reverse("home-tap"), {"block": "activity"}).status_code, 200)
        self.assertEqual(self.client.post(reverse("home-tap"), {"block": "Hello there"}).status_code, 400)
        rows = list(Event.objects.filter(kind="home_tap").values_list("workspace_id", "detail", "object_type"))
        self.assertEqual(rows, [(self.member.pk, "activity", "home")])
        set_feature("for_you_today", False)
        self.assertEqual(self.client.post(reverse("home-tap"), {"block": "activity"}).status_code, 400)


class InviteMateTests(PlanBase):
    """Fix 6c: a member's own link to invite a coursemate to their project. They send it themselves."""

    def setUp(self):
        set_feature("invite_mate", True)
        stage = om.ProjectStage.objects.create(scope=Scope.ECOSYSTEM, name="Prototype", position=100)
        self.project = om.Project.objects.create(title="Bus times", objectives="Tell students when the bus comes.", stage=stage,
                                                 lead=self.member, created_by=self.manager, scope=Scope.ECOSYSTEM)
        self.page = reverse("project-page", args=[self.project.pk])

    def test_off_by_default(self):
        set_feature("invite_mate", False)
        self.use(self.member)
        self.assertNotContains(self.client.get(self.page), "Invite a coursemate")

    def test_the_lead_makes_one_link_and_gets_words_to_change(self):
        from config.engage.models import ShareLink
        self.use(self.member)
        self.assertContains(self.client.get(self.page), "Invite a coursemate")
        response = self.client.post(reverse("project-invite", args=[self.project.pk]))
        self.assertRedirects(response, self.page + "?invite=1#invite", fetch_redirect_response=False)
        link = ShareLink.objects.get()
        self.assertRegex(link.slug, rf"^p{self.project.pk}-[a-f0-9]{{8}}$")
        self.assertEqual((link.created_by, link.label), (self.member, "Amina Fixture invites a coursemate · Bus times"))
        page = self.client.get(self.page + "?invite=1")
        self.assertContains(page, "I’m on DigiNorth working on Bus times. Join me here: ")
        self.assertContains(page, f"/j/{link.slug}/")
        self.assertContains(page, "DigiNorth never sends anything for you.")
        self.client.post(reverse("project-invite", args=[self.project.pk]))
        self.assertEqual(ShareLink.objects.count(), 1)

    def test_only_the_team_can_invite_and_not_before_the_check(self):
        from config.engage.models import Opening
        self.use(self.peer)   # not on the team, and this project isn't listed, so they can't even see it
        self.assertEqual(self.client.post(reverse("project-invite", args=[self.project.pk])).status_code, 404)
        Opening.objects.create(project=self.project, waiting_check=True, opened_by=self.manager)
        self.use(self.member)
        self.assertNotContains(self.client.get(self.page), "Invite a coursemate")
        self.assertEqual(self.client.post(reverse("project-invite", args=[self.project.pk])).status_code, 403)

    def test_the_coursemate_sees_who_invited_them_and_members_go_to_the_project(self):
        from config.engage.shares import member_invite
        link = member_invite(self.member, self.project)
        address = reverse("share-link", args=[link.slug])
        page = self.client.get(address)
        self.assertContains(page, "Amina invited you to work on Bus times")
        self.assertContains(page, 'content="Join Amina on DigiNorth"')
        self.assertEqual(link.visits.count(), 1)
        self.use(self.peer)
        self.assertRedirects(self.client.get(address), self.page, fetch_redirect_response=False)

    def test_it_shows_in_insights_with_the_team_links(self):
        from config.engage.shares import member_invite
        member_invite(self.member, self.project)
        self.use(self.manager)
        self.assertContains(self.client.get(reverse("share-links")), "Amina Fixture invites a coursemate · Bus times")


class PauseEmailsTests(PlanBase):
    """Fix 6b: "Pause my emails" stops everything but the weekly summary, and turns back on from the same page."""

    def test_pause_and_turn_back_on(self):
        from config.engage.emails import stop_link
        from config.engage.models import Unsubscribe
        from urllib.parse import urlparse
        address = urlparse(stop_link(self.member.pk, "pause")).path
        page = self.client.get(address)
        self.assertContains(page, "Pause your DigiNorth emails?")
        self.assertEqual(Unsubscribe.objects.count(), 0)            # opening the link alone changes nothing
        self.assertContains(self.client.post(address), "You’ll only get the weekly summary")
        self.assertEqual(set(Unsubscribe.objects.filter(workspace=self.member).values_list("kind", flat=True)),
                         {"quiet", "replies", "news", "alert", "personal"})
        self.assertContains(self.client.post(address, {"again": "1"}), "Your emails are back on")
        self.assertEqual(Unsubscribe.objects.count(), 0)
