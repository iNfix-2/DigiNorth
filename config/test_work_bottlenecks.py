"""The Work bottlenecks (29 Dec): Week 1 says why to start now, a first review can end in a win, the reviewer's words
show on approved work, "One change to make" is the default wording, the phone app gets the website's Week 1 help,
and a challenge notice no longer opens a post that doesn't exist."""
from datetime import timedelta
from uuid import uuid4

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from config.accounts.models import Role, Scope
from config.engage import drafts
from config.engage.models import Draft
from config.mobile import tests as mobile_tests   # not the class itself, or its tests would run twice
from config.operations import models as m, policies as p, services as s
from config.people import models as people
from config.test_people import workspace

WEEK1_ON_PHONE = "home_blocks, first_win, say_hello, feed_filters, post_starters, reply_starters, project_start, team_space, week1_next"


def hand_in(member, task, who="Students who wait an hour for the bus"):
    draft = Draft.objects.create(task=task, author=member, form="week1",
                                 data={"who": who, "why": "They miss lectures", "learn": "Python", "exploring": True,
                                       "next": "I'll ask three students how long they wait"})
    s.submit(member, task.pk, {**drafts.as_submission(draft), "evidence": []})


class WorkOnTheWebsite(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.member = workspace("amina", Role.MEMBER, Scope.ECOSYSTEM)
        cls.manager = workspace("w1lead", Role.MANAGEMENT, Scope.ECOSYSTEM)
        for capability in set(people.Capability.values) | set(p.GRANTS.values()):
            people.WorkspaceGrant.objects.get_or_create(workspace=cls.manager, capability=capability)
        program = people.ProgramReference.objects.create(scope=Scope.ECOSYSTEM, name="General Technology Foundations")
        version = m.ProgramVersion.objects.create(program=program, number=1, active=True, objectives="Learn by building.")
        cls.starts = timezone.localdate() + timedelta(days=11)
        cohort = m.Cohort.objects.create(scope=Scope.ECOSYSTEM, created_by=cls.manager, title="Foundations - Cohort 1", version=version,
                                         starts=cls.starts, ends=cls.starts + timedelta(days=27), capacity=25, status="active")
        cls.task = m.Task.objects.create(scope=Scope.ECOSYSTEM, created_by=cls.manager, title="Week 1: Introduction and problem mapping",
                                         description="Write about one problem, what you can bring, and the feedback you got.",
                                         assignee=cls.member, reviewer=cls.manager, cohort=cohort,
                                         due=timezone.now() + timedelta(days=17), status=m.Task.Status.ASSIGNED)

    def use(self, who):
        self.client.force_login(who.identity.user)

    def review(self, **data):
        version = self.task.submissions.order_by("-version").values_list("version", flat=True).first()
        return self.client.post(reverse("operations:action", args=["task", "review", self.task.pk]),
                                {"token": uuid4(), "version": version, **data})

    # ---- A reason to start now ----------------------------------------------------------------------------------------

    def test_the_card_says_what_week1_asks_and_why_to_start_now(self):
        self.use(self.member)
        page = self.client.get(reverse("operations:index", args=["work"]))
        when = f"{self.starts:%a} {self.starts.day} {self.starts:%b}"
        self.assertContains(page, "The first-week task for General Technology Foundations, planned to start on " + when + ". You can "
                                  "start now: one sentence about a problem you’ve noticed is enough for part 1.")
        self.assertContains(page, "Three short parts: a problem you’ve noticed, what you bring, and one next step.")
        self.assertNotContains(page, "the feedback you got")    # the task's description still lists the longer form
        self.assertContains(page, ">Start part 1</a>")
        # Once they've written something, the card is about carrying on.
        Draft.objects.create(task=self.task, author=self.member, form="week1", data={"who": "Farmers who lose crops"})
        page = self.client.get(reverse("operations:index", args=["work"]))
        self.assertNotContains(page, "You can start now")
        self.assertContains(page, ">Continue my draft</a>")

    # ---- The review ---------------------------------------------------------------------------------------------------

    def test_a_week1_review_offers_approval_first_and_asks_for_one_suggestion(self):
        hand_in(self.member, self.task)
        self.use(self.manager)
        page = self.client.get(reverse("operations:action", args=["task", "review", self.task.pk])).content.decode()
        approve, change, keep = (page.index(text) for text in ("Approve it, with one suggestion in your feedback", "Ask for one change",
                                                               "Keep it under review for now"))
        self.assertLess(approve, change)
        self.assertLess(change, keep)
        self.assertIn("Ask for a change only when a part is missing or isn&#x27;t theirs.", page)
        self.assertIn("Your feedback for Amina", page)
        self.assertIn("Amina sees this whether you approve it or ask for a change.", page)
        self.assertIn("Students who wait an hour for the bus", page)    # what they handed in, above the form

    def test_other_work_keeps_its_review_words(self):
        other = m.Task.objects.create(scope=Scope.ECOSYSTEM, created_by=self.manager, title="Prototype", assignee=self.member,
                                      reviewer=self.manager, status=m.Task.Status.ASSIGNED)
        s.submit(self.member, other.pk, {"title": "", "notes": "Done", "comments": "", "link": "", "evidence": []})
        self.use(self.manager)
        page = self.client.get(reverse("operations:action", args=["task", "review", other.pk]))
        self.assertContains(page, "Revision requested")
        self.assertNotContains(page, "Approve it, with one suggestion")

    def test_an_approval_shows_the_reviewers_note_to_the_member(self):
        hand_in(self.member, self.task)
        self.use(self.manager)
        self.assertEqual(self.review(status="approved", feedback="A real problem, in your words. One idea: time three buses.").status_code, 302)
        self.use(self.member)
        page = self.client.get(reverse("work-draft-preview", args=[self.task.pk]))
        self.assertContains(page, "W1lead verified this work.")
        self.assertContains(page, "W1lead’s note")
        self.assertContains(page, "A real problem, in your words. One idea: time three buses.")

    def test_work_that_comes_back_says_one_change_to_make(self):
        hand_in(self.member, self.task)
        self.use(self.manager)
        self.review(status="revision", feedback="Say who waits for the bus.")
        self.use(self.member)
        page = self.client.get(reverse("operations:index", args=["work"]))
        self.assertContains(page, "One change to make")
        self.assertNotContains(page, "Changes requested")
        self.assertNotContains(page, "You can start now")     # their work came back: the card is about the change


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class WorkOnThePhone(TestCase):
    login = mobile_tests.Mobile.login
    api = mobile_tests.Mobile.api

    def setUp(self):
        mobile_tests.Mobile.setUp(self)
        self.a.defaults["HTTP_X_DN_SUPPORTS"] = WEEK1_ON_PHONE

    def test_week1_on_the_phone_has_the_websites_help(self):
        work = self.api(self.a, f"work/{self.task.pk}")
        self.assertEqual(work["parts"][0]["chips"][0], "area")
        rows = work["starters"]["who"]
        self.assertEqual(rows[0], {"area": "", "taps": [{"text": t, "label": t.strip() + "…"} for t in drafts.STARTERS["who"]],
                                   "shown": True})
        self.assertIn({"area": "Farming and food", "shown": False}, [{k: r[k] for k in ("area", "shown")} for r in rows])
        self.assertEqual([t["text"] for t in work["starters"]["next"][0]["taps"]], list(drafts.STARTERS["next"]))
        # Part 3 is "Your next step": one sentence hands it in; feedback is folded away as optional.
        self.assertEqual(work["parts"][2]["title"], "Your next step")
        self.assertEqual(work["parts"][2]["fold"], ["peer", "facilitator"])
        self.assertEqual(work["feedbackBy"], "")
        self.assertEqual(work["summary"], "Three short parts: a problem you’ve noticed, what you bring, and one next step.")
        self.assertTrue(work["why"].startswith("Your first task. You can start now"))

    def test_a_build_without_the_next_step_keeps_the_part3_it_knows(self):
        self.a.defaults["HTTP_X_DN_SUPPORTS"] = WEEK1_ON_PHONE.replace(", week1_next", "")
        work = self.api(self.a, f"work/{self.task.pk}")
        self.assertNotIn("fold", work["parts"][2])
        self.assertIn("who", work["starters"])      # extra data an older build ignores

    def test_the_work_list_says_why_to_start_now_until_they_start(self):
        item = self.api(self.a, "work")["items"][0]
        self.assertEqual(item["summary"], "Three short parts: a problem you’ve noticed, what you bring, and one next step.")
        self.assertTrue(item["why"].startswith("Your first task. You can start now"))      # this task has no cohort
        version = self.api(self.a, f"work/{self.task.pk}")["version"]
        self.api(self.a, f"work/{self.task.pk}/save", {"version": str(version), "who": "Students who miss the bus"})
        self.assertNotIn("why", self.api(self.a, "work")["items"][0])

    def test_feedback_says_who_wrote_it(self):
        hand_in(self.member, self.task)
        m.WorkReview.objects.create(submission=self.task.submissions.get(), reviewer=self.reviewer, status=m.Task.Status.APPROVED,
                                    feedback="Clear. Try timing buses.")
        m.Task.objects.filter(pk=self.task.pk).update(status=m.Task.Status.APPROVED)
        work = self.api(self.a, f"work/{self.task.pk}")
        self.assertEqual((work["feedback"], work["feedbackBy"]), ("Clear. Try timing buses.", "Reviewer"))

    def test_a_challenge_notice_opens_community_not_a_post(self):
        m.Notice.objects.create(workspace=self.member, module="community", kind="community", target=5, title="New challenge",
                                event_key="community:challenge:5", link="/dashboard/community/challenges/5/")
        notice = self.api(self.a, "notices")["items"][0]
        self.assertEqual(notice["destination"], "community")
