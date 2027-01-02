"""Week 1 examples to tap (switch first_pick, website): once an area is tapped, three example problems.

Members left the first step when they had to think of a problem from nothing, and answered the questions they could tap.
The switch is off by default, so going live changes nothing until it is turned on.
"""
from django.urls import reverse

from config.behaviour.features import NATIVE_CLIENT, set_feature
from config.dashboard.member_home import pick
from config.engage.drafts import EXAMPLES, examples_on
from config.engage.models import Draft, FirstStep
from config.test_plan import PlanBase

FARM = EXAMPLES["Farming and food"][0]


class FirstPickTests(PlanBase):
    def test_off_by_default_the_card_is_as_before(self):
        self.use(self.member)
        page = self.home()
        self.assertEqual(page.context["home"]["action"]["kind"], "first-light")
        self.assertNotContains(page, "data-example")
        self.assertNotContains(page, "m-scroll")
        self.assertContains(page, "Tap an area, then finish the sentence.")

    def test_on_the_card_offers_examples_for_each_area_and_a_way_out(self):
        set_feature("first_pick", True)
        self.use(self.member)
        page = self.home()
        self.assertContains(page, "Tap an area, then pick the closest example or write your own.")
        self.assertContains(page, "Only you can see it until you choose to share it.")
        self.assertContains(page, 'class="m-pills m-scroll"')
        for area, texts in EXAMPLES.items():
            self.assertContains(page, f'data-area="{area}" hidden')        # hidden until that area is tapped
            for text in texts:
                self.assertContains(page, f'data-text="{text}"'.replace("'", "&#x27;"))
        self.assertContains(page, f'href="{reverse("open-projects")}"')
        self.assertContains(page, 'data-text="Students who "')               # writing their own still has its starts

    def test_an_example_saved_as_is_becomes_part1_privately(self):
        set_feature("first_pick", True)
        self.use(self.member)
        response = self.save_first(area="Farming and food", who=FARM)
        self.assertRedirects(response, reverse("dashboard"), fetch_redirect_response=False)
        step = FirstStep.objects.get(workspace=self.member)
        self.assertEqual((step.audience, step.post), (FirstStep.Audience.PRIVATE, None))
        draft = Draft.objects.get(task=self.task, author=self.member)
        self.assertEqual((draft.data["who"], draft.data["area"]), (FARM, "Farming and food"))
        self.assertEqual(pick(self.member)["kind"], "first-saved")

    def test_a_sentence_start_alone_is_still_not_saved(self):
        set_feature("first_pick", True)
        self.use(self.member)
        self.save_first(area="Farming and food", who="Farmers who")
        self.assertFalse(FirstStep.objects.exists())

    def test_week1_part1_shows_the_tapped_areas_examples_and_a_two_line_box(self):
        set_feature("first_pick", True)
        self.use(self.member)
        Draft.objects.create(task=self.task, author=self.member, form="week1", data={"area": "Transport"})
        page = self.client.get(reverse("work-draft", args=[self.task.pk]) + "?step=0")
        self.assertContains(page, "Tap an area, then pick the closest example or write one sentence.")
        self.assertContains(page, 'data-area="Transport">')                   # shown: the area they tapped
        self.assertContains(page, 'data-area="Health" hidden')
        self.assertContains(page, '<textarea name="who" rows="2"')

    def test_week1_part1_is_as_before_when_off(self):
        self.use(self.member)
        page = self.client.get(reverse("work-draft", args=[self.task.pk]) + "?step=0")
        self.assertNotContains(page, "data-example")
        self.assertContains(page, '<input name="who" type="text"')

    def test_the_phone_app_is_not_changed(self):
        set_feature("first_pick", True)
        native = NATIVE_CLIENT.set(True)
        try:
            self.assertFalse(examples_on())
        finally:
            NATIVE_CLIENT.reset(native)
