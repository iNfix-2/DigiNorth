"""Week 1 examples to tap (switch first_pick) on the phone app: a build that says it can show them (X-DN-Supports
first_pick) gets the website's example problems on Home's first step and Week 1 part 1. Builds in the stores send no
such word, so they keep what they always had."""
from datetime import timedelta

from django.test import TestCase, override_settings
from django.utils import timezone

from config.behaviour.features import set_feature
from config.engage import drafts
from config.engage import models as e
from config.mobile import tests as mobile_tests   # not the class itself, or its tests would run twice

OLD_BUILD = "home_blocks, first_win, say_hello, feed_filters, post_starters, reply_starters, project_start, team_space, week1_next"
NEW_BUILD = OLD_BUILD + ", first_pick"
FARM = drafts.EXAMPLES["Farming and food"][0]
GROUPS = [{"area": area, "taps": list(texts)} for area, texts in drafts.EXAMPLES.items()]


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class ExamplesOnThePhone(TestCase):
    login = mobile_tests.Mobile.login
    api = mobile_tests.Mobile.api

    def setUp(self):
        mobile_tests.Mobile.setUp(self)
        self.task.due = timezone.now() + timedelta(days=8)
        self.task.save()
        set_feature("first_win", True)
        set_feature("first_pick", True)

    def build(self, supports):
        self.a.defaults["HTTP_X_DN_SUPPORTS"] = supports

    def card(self):
        return next(row for row in self.api(self.a, "home")["blocks"] if row["kind"] == "next")

    def test_a_new_build_gets_the_examples_on_homes_first_step(self):
        self.build(NEW_BUILD)
        self.assertTrue(self.api(self.a, "me")["features"]["first_pick"])
        card = self.card()
        self.assertEqual(card["step"], "first-light")
        self.assertEqual(card["examples"], GROUPS)
        self.assertEqual(card["detail"], "Tap an area, then pick the closest example or write your own. Only you can see "
                                         "it until you choose to share it.")
        self.assertTrue(any("Students who " in group["taps"] for group in card["starters"]))   # writing their own still has its starts

    def test_a_build_in_the_stores_keeps_the_card_it_knows(self):
        self.build(OLD_BUILD)
        self.assertFalse(self.api(self.a, "me")["features"]["first_pick"])
        card = self.card()
        self.assertEqual(card["examples"], [])
        self.assertEqual(card["detail"], "Tap an area, then finish the sentence. Only you can see it until you choose to "
                                         "share it.")

    def test_switched_off_a_new_build_gets_no_examples(self):
        set_feature("first_pick", False)
        self.build(NEW_BUILD)
        self.assertFalse(self.api(self.a, "me")["features"]["first_pick"])
        self.assertEqual(self.card()["examples"], [])
        work = self.api(self.a, f"work/{self.task.pk}")
        self.assertEqual(work["examples"], [])
        self.assertNotEqual(work["parts"][0]["lead"], "Tap an area, then pick the closest example or write one sentence. "
                                                      "That's enough for now: you can add more later.")

    def test_an_example_saved_from_home_becomes_part1_privately(self):
        self.build(NEW_BUILD)
        self.api(self.a, "home/first", {"who": FARM, "area": "Farming and food"})
        step = e.FirstStep.objects.get(workspace=self.member)
        self.assertEqual((step.audience, step.post), (e.FirstStep.Audience.PRIVATE, None))
        draft = e.Draft.objects.get(task=self.task, author=self.member)
        self.assertEqual((draft.data["who"], draft.data["area"]), (FARM, "Farming and food"))
        self.assertEqual(self.card()["step"], "first-saved")

    def test_a_sentence_start_alone_is_still_refused(self):
        self.build(NEW_BUILD)
        self.api(self.a, "home/first", {"who": "Farmers who", "area": "Farming and food"}, 422)
        self.assertFalse(e.FirstStep.objects.exists())

    def test_week1_part1_on_a_new_build_has_the_examples_and_the_websites_lead(self):
        self.build(NEW_BUILD)
        work = self.api(self.a, f"work/{self.task.pk}")
        self.assertEqual(work["examples"], GROUPS)
        self.assertEqual(work["parts"][0]["chips"][0], "area")
        self.assertEqual(work["parts"][0]["lead"], "Tap an area, then pick the closest example or write one sentence. "
                                                   "That's enough for now: you can add more later.")
        self.assertNotEqual(work["parts"][1]["lead"], work["parts"][0]["lead"])     # only the part with the area taps
        self.assertIn("who", work["starters"])
        # Saving an example as it is: part 1 counts as written.
        self.api(self.a, f"work/{self.task.pk}/save", {"version": str(work["version"]), "area": "Farming and food", "who": FARM})
        draft = e.Draft.objects.get(task=self.task, author=self.member)
        self.assertEqual(draft.data["who"], FARM)

    def test_week1_on_a_build_in_the_stores_is_as_before(self):
        self.build(OLD_BUILD)
        work = self.api(self.a, f"work/{self.task.pk}")
        self.assertEqual(work["examples"], [])
        self.assertEqual(work["parts"][0]["lead"], drafts.steps_of(e.Draft.objects.get(task=self.task))[0]["lead"])

    def test_the_website_is_unchanged(self):
        self.assertTrue(drafts.examples_on())
