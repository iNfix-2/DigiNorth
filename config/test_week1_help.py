"""Week 1 help: sentence starters under each Week 1 box, Home saying only what the lighter Week 1 needs, and a member's
task links (notices and the weekly email) opening their writing page. The starters and the links each have a switch
(week1_starters, work_links); the lighter Home wording follows week1_light."""
from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from config.accounts.models import Role, Scope
from config.behaviour.features import set_feature
from config.dashboard.member_home import pick
from config.engage import emails
from config.engage.drafts import member_task_link, progress
from config.engage.models import Contribution, Draft
from config.operations import models as om, policies as p
from config.people import models as m
from config.test_people import workspace


class Week1HelpTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        # The plan's first win and Week 1 next step (switches first_win, week1_next) are tested in test_plan; these cover the paths before them.
        set_feature("first_win", False)
        set_feature("week1_next", False)
        cls.member = workspace("amina", Role.MEMBER, Scope.ECOSYSTEM)
        cls.manager = workspace("w1manager", Role.MANAGEMENT, Scope.ECOSYSTEM)
        for capability in set(m.Capability.values) | set(p.GRANTS.values()):
            m.WorkspaceGrant.objects.get_or_create(workspace=cls.manager, capability=capability)
        cls.task = om.Task.objects.create(scope=Scope.ECOSYSTEM, created_by=cls.manager, title="Week 1: Problem mapping",
                                          assignee=cls.member, reviewer=cls.manager, due=timezone.now() + timedelta(days=20),
                                          status=om.Task.Status.ASSIGNED)

    def use(self, who):
        self.client.force_login(who.identity.user)

    def url(self, step=None):
        base = reverse("work-draft", args=[self.task.pk])
        return base if step is None else f"{base}?step={step}"

    # ---- Sentence starters ---------------------------------------------------------------------------------------------

    def test_starters_sit_under_each_box_and_follow_the_area(self):
        self.use(self.member)
        page = self.client.get(self.url())
        self.assertContains(page, 'data-fill="who" data-text="Students who ">Students who…</button>')
        self.assertContains(page, 'data-fill="why" data-text="It matters because ">It matters because…</button>')
        # No area tapped yet: the general row shows and each area's row waits, hidden.
        self.assertContains(page, 'data-starters="who">')
        self.assertContains(page, 'data-starters="who" data-area="Transport" hidden>')
        self.client.post(self.url(), {"version": 1, "step": 0, "area": "Farming and food", "go": "save"})
        page = self.client.get(self.url(0))
        self.assertContains(page, 'data-starters="who" data-area="Farming and food">')
        self.assertContains(page, 'data-fill="who" data-text="Farmers who "')
        self.assertContains(page, 'data-starters="who" hidden>')
        self.assertContains(self.client.get(self.url(1)), 'data-fill="learn" data-text="I want to learn "')
        self.assertContains(self.client.get(self.url(2)), 'data-fill="next" data-text="This week I&#x27;ll ask "')

    def test_starters_switch_off_leaves_empty_boxes(self):
        set_feature("week1_starters", False)
        self.use(self.member)
        page = self.client.get(self.url())
        self.assertNotContains(page, "data-fill=")
        self.assertContains(page, "Which area is it in?")      # the lighter Week 1 is its own switch

    def test_a_box_with_only_the_first_words_is_not_written_yet(self):
        self.use(self.member)
        self.client.post(self.url(), {"version": 1, "step": 0, "who": "Students who ", "why": "It matters because", "go": "save"})
        draft = Draft.objects.get(task=self.task)
        self.assertEqual(draft.data["who"], "Students who ")     # kept as typed: it is theirs to finish
        self.assertEqual(progress(draft), (0, 3))
        self.assertFalse(Contribution.objects.filter(kind="draft").exists())   # not counted as a started draft either
        self.client.post(self.url(), {"version": draft.version, "step": 0, "who": "Students who miss lectures because buses are late",
                                      "go": "save"})
        draft.refresh_from_db()
        self.assertEqual(progress(draft), (1, 3))
        self.assertTrue(Contribution.objects.filter(kind="draft").exists())

    # ---- Home says only what is needed ---------------------------------------------------------------------------------

    def test_home_says_only_what_the_lighter_week1_needs(self):
        draft = Draft.objects.create(task=self.task, author=self.member, form="week1", version=3, data={"why": "Buses are late"})
        act = pick(self.member)
        self.assertEqual((act["kind"], act["title"], act["detail"]),
                         ("draft", "Continue your problem map", "Say what you'd like to learn, in a few words."))
        draft.data = {"why": "Buses are late", "learn": "Python", "exploring": True}
        draft.save()
        act = pick(self.member)
        self.assertEqual((act["title"], act["detail"]),
                         ("One part left in your Week 1", "Write one small next step. Then you can submit your Week 1."))
        self.assertEqual(act["url"], self.url(2))
        # The longer Week 1 needs both answers in part 1, so Home asks for it with the older words.
        set_feature("week1_light", False)
        act = pick(self.member)
        self.assertEqual((act["title"], act["detail"]),
                         ("Continue your problem map", "Say who faces the problem and why it matters in your Week 1 draft."))

    # ---- Links open the writing page -----------------------------------------------------------------------------------

    def notice(self, who, event):
        return om.Notice.objects.create(workspace=who, module=p.KINDS["task"], kind="task", target=self.task.pk,
                                        event_key=event, title="New task assignment")

    def test_a_members_task_notice_opens_their_writing_page(self):
        bell = self.notice(self.member, f"task:{self.task.pk}:assigned")
        home = self.notice(self.member, f"task:{self.task.pk}:other")
        self.use(self.member)
        self.assertRedirects(self.client.post(reverse("operations:notice", args=[bell.pk])), self.url(), fetch_redirect_response=False)
        self.assertRedirects(self.client.get(reverse("notice-open", args=[home.pk])), self.url(), fetch_redirect_response=False)
        bell.refresh_from_db()
        self.assertIsNotNone(bell.read)
        # Work sent back opens at the feedback.
        om.Task.objects.filter(pk=self.task.pk).update(status=om.Task.Status.REVISION)
        self.assertRedirects(self.client.post(reverse("operations:notice", args=[bell.pk])), self.url() + "#feedback",
                             fetch_redirect_response=False)

    def test_staff_and_the_switch_off_keep_the_record_page(self):
        record = reverse("operations:detail", args=["task", self.task.pk])
        staff = self.notice(self.manager, f"submission:{self.task.pk}:review")
        self.use(self.manager)
        self.assertRedirects(self.client.post(reverse("operations:notice", args=[staff.pk])), record, fetch_redirect_response=False)
        set_feature("work_links", False)
        mine = self.notice(self.member, f"task:{self.task.pk}:assigned")
        self.use(self.member)
        self.assertRedirects(self.client.post(reverse("operations:notice", args=[mine.pk])), record, fetch_redirect_response=False)
        self.assertRedirects(self.client.get(reverse("notice-open", args=[mine.pk])), record, fetch_redirect_response=False)

    def test_the_weekly_email_links_a_task_to_the_writing_page(self):
        def task_links():
            with patch.object(emails, "go_link", lambda email_id, path: path):
                found = emails.waiting_for(self.member, timezone.now() - timedelta(days=7))
                return [link for _title, _note, link in dict(emails.sections_for(1, found))["Your tasks"]]
        self.assertEqual(task_links(), [self.url()])
        set_feature("work_links", False)
        self.assertEqual(task_links(), [reverse("operations:detail", args=["task", self.task.pk])])

    def test_an_activity_report_keeps_its_own_form(self):
        om.Task.objects.filter(pk=self.task.pk).update(report=True)
        self.task.refresh_from_db()
        self.assertIsNone(member_task_link(self.member, self.task))
        self.assertEqual(member_task_link(self.member, om.Task(pk=self.task.pk, assignee=self.member)), self.url())
