"""Pictures, icons and gentle motion on member pages (switch: illustrations). With the switch on, member pages carry
the drawings, page title icons, Week 1 area icons and the class the motion hangs off; with it off they render as
before. Every drawing and icon named in the code must exist, and only real milestones get the celebration."""
import re
from datetime import timedelta
from pathlib import Path

from django.contrib.messages.storage.base import Message
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from config.accounts.models import Role, Scope
from config.behaviour.features import FEATURES, set_feature
from config.engage.drafts import AREAS
from config.engage.templatetags import member_shell as shell
from config.operations import models as om, policies as p
from config.people import models as m
from config.test_people import workspace

HERE = Path(__file__).resolve().parent


def static_root():
    return HERE / "static"


class VisualTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.member = workspace("pictures", Role.MEMBER, Scope.ECOSYSTEM)
        cls.quiet = workspace("quietone", Role.MEMBER, Scope.ECOSYSTEM)
        cls.manager = workspace("picmanager", Role.MANAGEMENT, Scope.ECOSYSTEM)
        for capability in set(m.Capability.values) | set(p.GRANTS.values()):
            m.WorkspaceGrant.objects.get_or_create(workspace=cls.manager, capability=capability)
        cls.task = om.Task.objects.create(scope=Scope.ECOSYSTEM, created_by=cls.manager, title="Week 1: Problem mapping",
                                          assignee=cls.member, reviewer=cls.manager, due=timezone.now() + timedelta(days=20),
                                          status=om.Task.Status.ASSIGNED)

    def use(self, who):
        self.client.force_login(who.identity.user)

    def body_class(self, page):
        return re.search(r'<body class="([^"]*)"', page.content.decode()).group(1)

    # ---- On (the default) -----------------------------------------------------------------------------------------------

    def test_the_switch_is_on_by_default(self):
        self.assertTrue(FEATURES["illustrations"][0])

    def test_member_pages_carry_the_class_the_motion_hangs_off(self):
        self.use(self.member)
        self.assertEqual(self.body_class(self.client.get(reverse("dashboard"))), "m-ui m-lively m-home")
        self.assertEqual(self.body_class(self.client.get(reverse("operations:index", args=["work"]))), "m-ui m-lively")

    def test_empty_pages_show_a_drawing_and_titles_an_icon(self):
        self.use(self.quiet)
        work = self.client.get(reverse("operations:index", args=["work"]))
        self.assertContains(work, 'class="m-pic"')
        self.assertContains(work, "images/member/art/tasks.svg")
        self.assertContains(work, '<span class="m-badge" aria-hidden="true">')
        self.assertContains(work, "#clipboard-list")
        meetings = self.client.get(reverse("operations:index", args=["meetings"]))
        self.assertContains(meetings, "images/member/art/calendar.svg")
        self.assertContains(meetings, '<section class="m-card m-empty-state"><img class="m-pic" src="/static/images/member/art/calendar.svg"')

    def test_week1_areas_have_icons(self):
        self.use(self.member)
        page = self.client.get(reverse("work-draft", args=[self.task.pk]))
        self.assertContains(page, 'value="Farming and food"><svg class="icon" aria-hidden="true">')
        self.assertContains(page, "#sprout")
        self.assertContains(page, "#bus")

    def test_home_next_step_shows_the_drawing_for_its_kind(self):
        self.use(self.member)
        page = self.client.get(reverse("dashboard")).content.decode()
        # Whichever step Home picks, its picture is one of the drawings (or the original one for kinds without its own).
        self.assertRegex(page, r'class="m-art(-mini)?" src="[^"]*images/member/(art/[a-z]+|ideas)\.svg"')

    # ---- Off: pages as before -------------------------------------------------------------------------------------------

    def test_switch_off_member_pages_look_as_before(self):
        set_feature("illustrations", False)
        self.use(self.quiet)
        work = self.client.get(reverse("operations:index", args=["work"]))
        self.assertEqual(self.body_class(work), "m-ui")
        self.assertEqual(self.body_class(self.client.get(reverse("dashboard"))), "m-ui m-home")
        self.assertNotContains(work, "m-pic")
        self.assertNotContains(work, "m-badge")
        self.assertContains(work, '<span class="m-circle"><svg class="icon" aria-hidden="true">')
        home = self.client.get(reverse("dashboard"))
        self.assertNotContains(home, "images/member/art/")
        self.assertNotContains(home, "m-art-mini")
        self.use(self.member)
        draft = self.client.get(reverse("work-draft", args=[self.task.pk]))
        self.assertContains(draft, 'value="Farming and food">Farming and food</label>')
        self.assertNotContains(draft, "#sprout")

    def test_staff_pages_never_change(self):
        self.use(self.manager)
        page = self.client.get(reverse("dashboard"))
        self.assertNotContains(page, "m-lively")
        self.assertNotContains(page, "images/member/art/")

    # ---- Celebrations only for real milestones --------------------------------------------------------------------------

    def test_only_milestones_get_the_celebration(self):
        for text in ("Submitted. Ada will review it, usually within a few days.", "You're on the Solar kiosk team.",
                     "Your project is ready. Add a first to-do or invite someone.", "Step finished. Well done.",
                     "You're in! +10 points. Your entry is on the feed for everyone to see.",
                     "Thank you. You're listed as a mentor. The DigiNorth team will ask you before matching anyone."):
            self.assertEqual(shell.toast_kind(Message(25, text)), "celebrate", text)
        for text in ("Saved.", "Reply posted.", "Shared in Community.", "Marked as not done.", "Your reply was deleted."):
            self.assertEqual(shell.toast_kind(Message(25, text)), "", text)
        set_feature("illustrations", False)
        self.assertEqual(shell.toast_kind(Message(25, "Submitted. The team will review it.")), "")

    def test_a_milestone_toast_has_confetti_and_others_do_not(self):
        from django.contrib.messages import constants
        from django.template.loader import render_to_string
        html = render_to_string("member/messages.html", {"messages": [Message(constants.SUCCESS, "Step finished. Well done."),
                                                                      Message(constants.SUCCESS, "Saved.")]})
        self.assertEqual(html.count('class="m-toast m-celebrate"'), 1)
        self.assertEqual(html.count("<i class=\"m-confetti\" aria-hidden=\"true\">"), 1)
        self.assertEqual(html.count('<p class="m-toast">'), 1)

    def test_the_milestone_wording_is_still_what_the_views_say(self):
        """If someone rewords a confirmation, the celebration silently stops: keep the two in step."""
        source = "".join(path.read_text() for path in HERE.rglob("*.py")
                         if "test" not in path.name and "migrations" not in path.parts)
        for start in shell.MILESTONES:
            self.assertIn('"' + start.rstrip(), source, start)

    # ---- Every picture named exists -------------------------------------------------------------------------------------

    def test_every_drawing_exists_and_is_small(self):
        art = static_root() / "images" / "member" / "art"
        for name in shell.ART:
            path = art / f"{name}.svg"
            self.assertTrue(path.exists(), name)
            self.assertLess(path.stat().st_size, 8000, name)
            self.assertTrue(path.read_text().startswith('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 340 280"'), name)
        self.assertLessEqual(set(shell.ART_FOR_ACTION.values()), shell.ART)

    def test_every_icon_named_is_in_the_icon_file(self):
        symbols = set(re.findall(r'<symbol id="([a-z0-9-]+)"', (static_root() / "images" / "icons.svg").read_text()))
        for name in set(shell.PAGE_ICONS.values()) | set(shell.AREA_ICONS.values()):
            self.assertIn(name, symbols)

    def test_every_week1_area_has_an_icon(self):
        self.assertEqual(set(AREAS), set(shell.AREA_ICONS))

    def test_every_home_step_kind_has_a_drawing_or_keeps_the_original(self):
        source = (HERE / "dashboard" / "member_home.py").read_text()
        kinds = set(re.findall(r'action\("([a-z-]+)"', source))
        self.assertLessEqual(kinds - {"explore"}, set(shell.ART_FOR_ACTION))
