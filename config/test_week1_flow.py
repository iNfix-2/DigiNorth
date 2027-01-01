"""Week 1 flow fixes (1 Jan 2027), from the review of where members stop.

1. One way in (switch work_links, already on): a member opening their own task's record page from an older link (the
   welcome email, My work, a bookmark) goes to their writing page. ?view=record still shows the record page.
2. Hand in from part 3 (switch hand_in_here, website, off by default): once the other parts are done, the last part
   saves and hands the work in with one button.
3. Start from my application (switch from_application, website, off by default): a member who described a problem when
   they applied starts part 1 from their own words, which they can change before anything is added.
"""
from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from config.behaviour.features import NATIVE_CLIENT, set_feature
from config.dashboard.member_home import pick
from config.engage.drafts import application_words
from config.engage.models import Draft
from config.operations import models as om
from config.people import models as m
from config.test_plan import PlanBase

PART1 = {"area": "Transport", "who": "Students who live off campus miss lectures when the bus is late"}
PART2 = {"learn": "I want to learn how to build a small app", "skill": "I can draw and explain things clearly"}
NEXT = {"next": "This week I'll ask five students how often the bus is late"}


class Week1Base(PlanBase):
    def setUp(self):
        set_feature("week1_light", True)
        set_feature("week1_next", True)

    def draft(self, **data):
        return Draft.objects.create(task=self.task, author=self.member, form="week1", data=data)

    def write(self, step, go, **values):
        draft = Draft.objects.get(task=self.task, author=self.member)
        return self.client.post(reverse("work-draft", args=[self.task.pk]), {"version": draft.version, "step": step, "go": go, **values})


class OneWayInTests(Week1Base):
    def record(self, query=""):
        return self.client.get(reverse("operations:detail", args=["task", self.task.pk]) + query)

    def test_the_record_page_opens_the_writing_page_for_the_member(self):
        self.use(self.member)
        self.assertRedirects(self.record(), reverse("work-draft", args=[self.task.pk]), fetch_redirect_response=False)

    def test_view_record_still_shows_the_record_page(self):
        self.use(self.member)
        page = self.record("?view=record")
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "Write my Week 1")

    def test_work_sent_back_opens_at_the_feedback(self):
        om.Task.objects.filter(pk=self.task.pk).update(status=om.Task.Status.REVISION)
        self.use(self.member)
        self.assertRedirects(self.record(), reverse("work-draft", args=[self.task.pk]) + "#feedback", fetch_redirect_response=False)

    def test_handed_in_work_opens_what_they_handed_in(self):
        om.Task.objects.filter(pk=self.task.pk).update(status=om.Task.Status.SUBMITTED)
        self.use(self.member)
        response = self.record()
        self.assertRedirects(response, reverse("work-draft", args=[self.task.pk]), fetch_redirect_response=False)
        self.assertRedirects(self.client.get(response.url), reverse("work-draft-preview", args=[self.task.pk]), fetch_redirect_response=False)

    def test_cancelled_or_not_yet_started_tasks_keep_their_record_page(self):
        self.use(self.member)
        om.Task.objects.filter(pk=self.task.pk).update(status=om.Task.Status.CANCELLED)
        self.assertEqual(self.record().status_code, 200)
        om.Task.objects.filter(pk=self.task.pk).update(status=om.Task.Status.ASSIGNED, starts=timezone.now() + timedelta(days=3))
        self.assertEqual(self.record().status_code, 200)

    def test_staff_and_the_switch_off_keep_the_record_page(self):
        self.use(self.manager)
        self.assertEqual(self.record().status_code, 200)
        set_feature("work_links", False)
        self.use(self.member)
        self.assertEqual(self.record().status_code, 200)

    def test_the_writing_page_links_instructions_and_a_way_to_report_a_problem(self):
        om.Task.objects.filter(pk=self.task.pk).update(instructions="Write one sentence about a problem.")
        self.use(self.member)
        page = self.client.get(reverse("work-draft", args=[self.task.pk]))
        self.assertContains(page, reverse("operations:detail", args=["task", self.task.pk]) + "?view=record")
        self.assertContains(page, reverse("operations:action", args=["task", "blocker", self.task.pk]))
        self.assertContains(page, "Report a problem")


class HandInHereTests(Week1Base):
    def last_part(self):
        return self.client.get(reverse("work-draft", args=[self.task.pk]) + "?step=2")

    def test_off_the_last_part_opens_the_preview_as_before(self):
        self.draft(**PART1, **PART2)
        self.use(self.member)
        page = self.last_part()
        self.assertContains(page, "Preview submission")
        self.assertNotContains(page, 'value="handin"')
        self.write(2, "handin", **NEXT)
        self.assertFalse(om.Submission.objects.exists())

    def test_on_the_last_part_hands_in_once_the_other_parts_are_done(self):
        set_feature("hand_in_here", True)
        self.draft(**PART1, **PART2)
        self.use(self.member)
        page = self.last_part()
        self.assertContains(page, 'value="handin"')
        self.assertContains(page, "Hand in Week 1")
        self.assertContains(page, "Preview first")
        self.assertNotContains(page, "Preview submission")

    def test_on_but_an_earlier_part_missing_keeps_the_preview(self):
        set_feature("hand_in_here", True)
        self.draft(**PART1)
        self.use(self.member)
        page = self.last_part()
        self.assertContains(page, "Preview submission")
        self.assertNotContains(page, 'value="handin"')

    def test_one_tap_saves_and_hands_in(self):
        set_feature("hand_in_here", True)
        self.draft(**PART1, **PART2)
        self.use(self.member)
        token = self.last_part().context["token"]
        response = self.write(2, "handin", token=token, **NEXT)
        self.assertRedirects(response, reverse("work-draft-preview", args=[self.task.pk]), fetch_redirect_response=False)
        submission = om.Submission.objects.get(task=self.task)
        self.assertIn(NEXT["next"], submission.notes)
        self.assertIn(PART1["who"], submission.notes)
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, om.Task.Status.SUBMITTED)
        self.assertContains(self.client.get(response.url), "Handed in. That&#x27;s your first piece of work on DigiNorth.")
        # A second tap (the same form again) hands nothing in twice.
        again = self.client.post(reverse("work-draft", args=[self.task.pk]), {"version": 99, "step": 2, "go": "handin", "token": token, **NEXT})
        self.assertRedirects(again, reverse("work-draft-preview", args=[self.task.pk]), fetch_redirect_response=False)
        self.assertEqual(om.Submission.objects.filter(task=self.task).count(), 1)

    def test_an_empty_last_part_is_saved_and_nothing_is_handed_in(self):
        set_feature("hand_in_here", True)
        self.draft(**PART1, **PART2)
        self.use(self.member)
        token = self.last_part().context["token"]
        response = self.write(2, "handin", token=token, next="")
        self.assertRedirects(response, reverse("work-draft", args=[self.task.pk]) + "?step=2", fetch_redirect_response=False)
        self.assertFalse(om.Submission.objects.exists())
        self.assertContains(self.client.get(response.url), "Part 3, Next step, still needs a few words.")

    def test_work_sent_back_says_hand_in_again(self):
        set_feature("hand_in_here", True)
        self.draft(**PART1, **PART2, **NEXT)
        self.use(self.member)
        token = self.last_part().context["token"]
        self.write(2, "handin", token=token, **NEXT)
        submission = om.Submission.objects.get(task=self.task)
        om.Task.objects.filter(pk=self.task.pk).update(status=om.Task.Status.REVISION)
        om.WorkReview.objects.create(submission=submission, reviewer=self.manager, status="revision", feedback="Say what goes wrong.")
        self.assertContains(self.last_part(), "Hand in again")

    def test_the_phone_app_is_not_changed(self):
        set_feature("hand_in_here", True)
        from config.engage.drafts import hand_in_here
        native = NATIVE_CLIENT.set(True)
        try:
            self.assertFalse(hand_in_here())
        finally:
            NATIVE_CLIENT.reset(native)


class FromApplicationTests(Week1Base):
    PROBLEM = "3D printers in Nigeria are almost all imported, costly and hard to repair."
    AUDIENCE = "Students and small workshops who need parts made locally."
    WHY = "Without local printers, simple parts take weeks to arrive."

    def setUp(self):
        super().setUp()
        self.application = m.PortalApplication.objects.get(member__identity=self.member.identity)
        m.PortalIdea.objects.create(application=self.application, title="Local 3D printer", problem=self.PROBLEM,
                                    audience=self.AUDIENCE, importance=self.WHY)

    def part1(self):
        return self.client.get(reverse("work-draft", args=[self.task.pk]) + "?step=0")

    def test_off_there_is_no_card(self):
        self.use(self.member)
        self.assertNotContains(self.part1(), "Start from my application")
        self.assertNotEqual(pick(self.member)["kind"], "application")

    def test_on_part1_offers_the_members_own_words(self):
        set_feature("from_application", True)
        self.use(self.member)
        page = self.part1()
        self.assertContains(page, "Start from my application")
        self.assertContains(page, self.PROBLEM)
        self.assertContains(page, self.AUDIENCE)
        self.assertContains(page, self.WHY)
        self.assertFalse(Draft.objects.get(task=self.task, author=self.member).data)   # nothing copied until they press Add

    def test_on_home_points_to_it_before_the_first_step_card(self):
        set_feature("from_application", True)
        act = pick(self.member)
        self.assertEqual((act["kind"], act["label"]), ("application", "Use my application"))
        self.assertEqual(act["url"], reverse("work-draft", args=[self.task.pk]) + "?step=0")
        self.assertIn("3D printers in Nigeria", act["detail"])

    def test_add_copies_what_they_kept_and_the_application_stays(self):
        set_feature("from_application", True)
        self.use(self.member)
        self.part1()
        response = self.write(0, "application", who="3D printers here are imported and hard to repair.", why=self.WHY)
        self.assertRedirects(response, reverse("work-draft", args=[self.task.pk]) + "?step=0", fetch_redirect_response=False)
        data = Draft.objects.get(task=self.task, author=self.member).data
        self.assertEqual((data["who"], data["why"]), ("3D printers here are imported and hard to repair.", self.WHY))
        self.assertEqual(m.PortalIdea.objects.get(application=self.application).problem, self.PROBLEM)
        page = self.client.get(response.url)
        self.assertContains(page, "Added from your application.")
        self.assertNotContains(page, "Start from my application")           # part 1 is written now
        self.assertNotEqual(pick(self.member)["kind"], "application")

    def test_their_own_words_are_never_replaced(self):
        set_feature("from_application", True)
        self.draft(why="It wastes a lot of time")
        self.use(self.member)
        self.assertNotContains(self.part1(), "Start from my application")   # part 1 is already started
        from config.engage.drafts import application_merge
        merged = application_merge(Draft.objects.get(task=self.task, author=self.member), "Students who wait for parts", "Other words")
        self.assertEqual(merged, {"who": "Students who wait for parts"})

    def test_too_little_in_the_application_or_none_means_no_card(self):
        set_feature("from_application", True)
        m.PortalIdea.objects.filter(application=self.application).update(problem="communication", audience="")
        self.assertIsNone(application_words(self.member))
        self.use(self.peer)                                                  # applied on the short form: no idea at all
        self.assertIsNone(application_words(self.peer))

    def test_a_member_without_an_application_idea_cannot_post_one(self):
        set_feature("from_application", True)
        peer_task = om.Task.objects.create(scope=self.task.scope, created_by=self.manager, title="Week 1: Problem mapping",
                                           assignee=self.peer, reviewer=self.manager, due=self.task.due, status=om.Task.Status.ASSIGNED)
        self.use(self.peer)
        self.client.get(reverse("work-draft", args=[peer_task.pk]))
        draft = Draft.objects.get(task=peer_task, author=self.peer)
        response = self.client.post(reverse("work-draft", args=[peer_task.pk]), {"version": draft.version, "step": 0, "go": "application", "who": "x" * 60})
        self.assertEqual(response.status_code, 403)

    def test_the_phone_app_is_not_changed(self):
        set_feature("from_application", True)
        native = NATIVE_CLIENT.set(True)
        try:
            self.assertIsNone(application_words(self.member))
        finally:
            NATIVE_CLIENT.reset(native)
