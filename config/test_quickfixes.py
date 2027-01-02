"""The 1 January audit's three quick fixes (P0), each behind its own website switch, all off by default.

1. One name for each Week 1 part (week1_names): Home, My work and the writing page call the parts Problem, What I bring and
   Next step, as the writing page's tabs already do, with one count (parts written). "Your first steps" waits for hand-in.
2. The Week 1 button stays in view on phones (week1_pin): the writing page marks itself so the stylesheet pins its button
   row at the bottom of a phone-size screen in place of the bottom bar.
3. Home leads with one step (home_one_step): until part 1 is saved, Brain Break, About you and Learn are short rows under
   the step. A mentor request waiting for the member keeps its full card.
"""
from pathlib import Path

from django.urls import reverse

from config.behaviour.features import NATIVE_CLIENT, set_feature
from config.dashboard.member_home import home, one_step, pick, progress_card
from config.engage.models import Draft
from config.learning.models import MentorProfile
from config.operations import models as om
from config.test_plan import PlanBase

PART1 = {"area": "Transport", "who": "Students who live off campus miss lectures when the bus is late"}
PART2 = {"learn": "I want to learn how to build a small app", "skill": "I can draw and explain things clearly"}
NAMES = ["Problem", "What I bring", "Next step"]
OLD_NAMES = ["Identify a problem", "Skills & learning goals", "Your next step"]


class QuickFixBase(PlanBase):
    def setUp(self):
        set_feature("week1_light", True)
        set_feature("week1_next", True)

    def draft(self, **data):
        return Draft.objects.create(task=self.task, author=self.member, form="week1", data=data)

    def writing(self, step=0):
        return self.client.get(reverse("work-draft", args=[self.task.pk]) + f"?step={step}")

    def native(self, call):
        token = NATIVE_CLIENT.set(True)
        try:
            return call()
        finally:
            NATIVE_CLIENT.reset(token)


class OneNameTests(QuickFixBase):
    def test_off_keeps_the_older_headings_and_counters(self):
        self.draft(**PART1)
        self.use(self.member)
        page = self.home()
        card = page.context["home"]["progress"]
        self.assertEqual([row["title"] for row in card["sections"]], OLD_NAMES)
        self.assertEqual(card["status"], "1 of 3 sections drafted")
        self.assertContains(page, 'class="m-ring')
        self.assertContains(self.writing(0), "<h2>Identify a problem</h2>", html=False)

    def test_home_uses_the_tab_names_and_one_count(self):
        set_feature("week1_names", True)
        self.draft(**PART1)
        self.use(self.member)
        page = self.home()
        card = page.context["home"]["progress"]
        self.assertEqual([row["title"] for row in card["sections"]], NAMES)
        self.assertEqual(card["status"], "1 of 3 parts written")
        self.assertEqual([row["current"] for row in card["sections"]], [False, True, False])
        self.assertNotContains(page, 'class="m-ring')
        self.assertNotContains(page, "sections drafted")
        for old in ("Identify a problem", "Skills &amp; learning goals", "Your first steps"):
            self.assertNotContains(page, old)

    def test_the_writing_page_heading_matches_its_tab(self):
        set_feature("week1_names", True)
        self.draft(**PART1)
        self.use(self.member)
        for step, name in enumerate(NAMES):
            page = self.writing(step)
            self.assertContains(page, f"<h2>{name}</h2>", html=False)
            self.assertContains(page, f"{step + 1}. {name}</a>", html=False)
            self.assertEqual(page.context["step_title"], name)
        self.assertContains(self.writing(1), "1 of 3 parts written")

    def test_my_work_counts_parts_and_names_the_next_one(self):
        set_feature("week1_names", True)
        self.draft(**PART1)
        self.use(self.member)
        page = self.client.get(reverse("operations:index", args=["work"]))
        self.assertContains(page, "1 of 3 parts written · Next: What I bring")
        self.assertNotContains(page, "m-progressbar")
        self.assertNotContains(page, 'class="m-ring')
        self.assertEqual([row["title"] for row in page.context["work"]["sections"]], NAMES)

    def test_my_work_before_anything_is_written(self):
        set_feature("week1_names", True)
        self.use(self.member)
        page = self.client.get(reverse("operations:index", args=["work"]))
        self.assertContains(page, "0 of 3 parts written")
        self.assertContains(page, "Start part 1")

    def test_the_next_step_card_names_the_next_part(self):
        set_feature("week1_names", True)
        self.draft(**PART1)
        act = pick(self.member)
        self.assertEqual((act["kind"], act["title"]), ("draft", "Continue your Week 1"))
        self.assertTrue(act["detail"].startswith("Next: What I bring. "), act["detail"])
        self.draft_two_parts()
        act = pick(self.member)
        self.assertEqual(act["kind"], "draft")
        self.assertEqual(act["title"], "One sentence left in your Week 1")

    def draft_two_parts(self):
        Draft.objects.filter(task=self.task, author=self.member).update(data={**PART1, **PART2})

    def test_first_steps_wait_for_hand_in(self):
        set_feature("week1_names", True)
        set_feature("first_share", True)
        self.draft(**PART1)
        self.assertIsNone(home(self.member)["firsts"])
        om.Submission.objects.create(task=self.task, author=self.member, version=1, notes="Week 1")
        self.assertIsNotNone(home(self.member)["firsts"])

    def test_the_phone_app_keeps_its_names(self):
        self.draft(**PART1)
        before = self.native(lambda: progress_card(self.member))
        set_feature("week1_names", True)
        after = self.native(lambda: progress_card(self.member))
        self.assertEqual(after["sections"], before["sections"])
        self.assertEqual(after["status"], "1 of 3 sections drafted")
        self.assertEqual(after["sections"][0]["title"], "Identify a problem")

    def test_other_work_keeps_its_sections(self):
        set_feature("week1_names", True)
        om.Task.objects.filter(pk=self.task.pk).update(title="Project report")
        Draft.objects.create(task=self.task, author=self.member, form="general", data={"notes": "What I did"})
        card = progress_card(self.member)
        self.assertEqual(card["status"], "1 of 1 section drafted")
        self.assertFalse(card["one_count"])


class PinTests(QuickFixBase):
    def test_off_the_page_is_as_before(self):
        self.draft(**PART1)
        self.use(self.member)
        page = self.writing(1)
        self.assertNotContains(page, "m-pin")
        self.assertNotContains(page, "m-dock")

    def test_on_the_week1_page_pins_its_button_row(self):
        set_feature("week1_pin", True)
        self.draft(**PART1)
        self.use(self.member)
        page = self.writing(1)
        self.assertContains(page, 'class="m-ui', count=1)
        self.assertRegex(page.content.decode(), r'<body class="m-ui[^"]* m-pin"')
        self.assertContains(page, 'class="m-pair m-wrap m-dock"', count=1)
        self.assertContains(page, 'name="go" value="next"')          # the button itself is unchanged
        self.assertContains(page, 'class="m-bottom"')               # still drawn: the stylesheet hides it on this page

    def test_other_work_is_not_pinned(self):
        set_feature("week1_pin", True)
        om.Task.objects.filter(pk=self.task.pk).update(title="Project report")
        Draft.objects.create(task=self.task, author=self.member, form="general", data={})
        self.use(self.member)
        page = self.client.get(reverse("work-draft", args=[self.task.pk]))
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, "m-dock")

    def test_the_stylesheet_pins_the_row_only_on_phone_size_screens(self):
        css = (Path(__file__).resolve().parent / "static" / "css" / "member.css").read_text(encoding="utf-8")
        block = css[css.index("/* Switch week1_pin"):]
        self.assertIn("@media (max-width:960px)", block)
        for rule in (".m-pin .m-bottom {display:none}", ".m-pin [data-draft].m-card {min-width:0;overflow:visible}",
                     "position:sticky;bottom:0", "env(safe-area-inset-bottom)"):
            self.assertIn(rule, block)


class OneStepTests(QuickFixBase):
    def setUp(self):
        super().setUp()
        for key in ("brain_break", "about_you", "learning"):
            set_feature(key, True)

    def test_off_home_shows_every_card(self):
        self.use(self.member)
        page = self.home()
        self.assertEqual(page.context["home"]["quiet"], [])
        self.assertContains(page, "Daily Brain Break")
        self.assertNotContains(page, "Also here for you")

    def test_on_the_three_cards_become_short_rows_under_the_step(self):
        set_feature("home_one_step", True)
        self.use(self.member)
        page = self.home()
        found = page.context["home"]
        self.assertEqual([row["key"] for row in found["quiet"]], ["brainbreak", "about", "learning"])
        text = page.content.decode()
        self.assertIn("Also here for you", text)
        self.assertNotIn("Daily Brain Break", text)
        self.assertNotIn('id="m-learn-title"', text)
        self.assertLess(text.index('data-block="next-step"'), text.index('data-block="quiet"'))
        self.assertEqual(text.count('id="about-title"'), 1)          # About you still answers in place, inside its row
        self.assertIn(reverse("learn-plan"), text)

    def test_once_part_1_is_saved_home_is_as_before(self):
        set_feature("home_one_step", True)
        self.draft(**PART1)
        self.assertFalse(one_step(self.member))
        self.assertEqual(home(self.member)["quiet"], [])

    def test_a_mentor_request_keeps_its_full_card(self):
        set_feature("home_one_step", True)
        MentorProfile.objects.create(member=self.member)             # invited: an answer is waiting on them
        self.use(self.member)
        page = self.home()
        self.assertEqual([row["key"] for row in page.context["home"]["quiet"]], ["brainbreak", "about"])
        self.assertContains(page, 'id="m-learn-title"')

    def test_no_week1_no_change(self):
        set_feature("home_one_step", True)
        om.Task.objects.filter(pk=self.task.pk).update(status=om.Task.Status.APPROVED)
        self.assertFalse(one_step(self.member))

    def test_the_phone_app_keeps_its_home(self):
        set_feature("home_one_step", True)
        self.assertTrue(one_step(self.member))
        self.assertFalse(self.native(lambda: one_step(self.member)))
