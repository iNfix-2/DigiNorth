"""Meeting flyers: added on the meeting form, then shown on the homepage, the member pages and in the phone app."""
import tempfile
from datetime import datetime, timedelta
from io import BytesIO, StringIO
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from config.accounts.models import Role, Scope
from config.operations import flyers, models as m, policies as p
from config.people.models import WorkspaceGrant
from config.people.public_events import homepage_events
from config.settings import STORAGES
from config.test_people import workspace

LAGOS = ZoneInfo("Africa/Lagos")
CARD = "Show on the DigiNorth homepage"


def flyer(name="flyer.png", size=(1200, 1600), form="PNG", color="navy"):
    out = BytesIO()
    Image.new("RGB", size, color).save(out, form)
    return SimpleUploadedFile(name, out.getvalue())


class FlyerTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.manager = workspace("flyermanager", Role.MANAGEMENT, Scope.ECOSYSTEM)
        cls.member = workspace("flyermember", Role.MEMBER, Scope.ECOSYSTEM)
        for row in (cls.manager, cls.member):
            row.identity.development_only = False
            row.identity.save(update_fields=["development_only"])
        WorkspaceGrant.objects.get_or_create(workspace=cls.manager, capability=p.GRANTS["meetings"])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        stores = {**STORAGES, "work_private": {**STORAGES["work_private"], "OPTIONS": {"location": folder.name}}}
        change = override_settings(STORAGES=stores)
        change.enable()
        self.addCleanup(change.disable)
        self.client.force_login(self.manager.identity.user)

    def pictures(self):
        return sorted(path.name for path in self.folder.rglob("*.webp"))

    def save(self, meeting=None, status=302, **data):
        address = reverse("operations:action", args=["meeting", "edit", meeting.pk]) if meeting else reverse("operations:action", args=["meeting", "create", 0])
        starts = timezone.localtime() + timedelta(days=3)
        with self.captureOnCommitCallbacks(execute=True):
            page = self.client.post(address, {
                "token": uuid4(), "title": "Homebrew", "purpose": "Meet people", "format": "hybrid", "audience": "invited",
                "starts": f"{starts:%Y-%m-%dT%H:%M}", "ends": f"{starts + timedelta(hours=1):%Y-%m-%dT%H:%M}",
                "location": "Hall A1", "online_url": "https://meet.example.test/private", "status": "scheduled", **data})
        self.assertEqual(page.status_code, status, page.context and page.context["form"].errors if status == 302 else "")
        return page if status != 302 else m.Meeting.objects.latest("pk")

    def test_create_with_flyer_reaches_homepage_member_pages_and_app(self):
        self.assertContains(self.client.get(reverse("operations:action", args=["meeting", "create", 0])), CARD)
        meeting = self.save(flyer=flyer(), homepage="on")
        self.assertEqual(meeting.audience, "scope")   # what the public can see, every member can see
        self.assertEqual(len(self.pictures()), 2)
        self.client.logout()
        page = self.client.get("/")
        self.assertContains(page, 'class="cover-next"')
        self.assertContains(page, "Upcoming event")
        self.assertContains(page, "Hall A1, and online")
        self.assertNotContains(page, "meet.example.test")
        for address, width in ((meeting.flyer_url, 1080), (meeting.flyer_small_url, 480)):
            self.assertContains(page, address)
            got = self.client.get(address)
            self.assertEqual((got.status_code, got["Content-Type"]), (200, "image/webp"))
            self.assertEqual(Image.open(BytesIO(got.content)).width, width)
        self.client.force_login(self.member.identity.user)
        self.assertContains(self.client.get(reverse("dashboard")), meeting.flyer_small_url)
        self.assertContains(self.client.get(reverse("operations:detail", args=["meeting", meeting.pk])), meeting.flyer_url)
        self.client.force_login(self.manager.identity.user)
        self.assertContains(self.client.get(reverse("operations:detail", args=["meeting", meeting.pk])), meeting.flyer_small_url)

    def test_edit_keeps_replaces_and_removes(self):
        meeting = self.save(flyer=flyer())
        first, kept = meeting.flyer_url, self.pictures()
        self.assertContains(self.client.get(reverse("operations:action", args=["meeting", "edit", meeting.pk])), "Remove this flyer")
        self.save(meeting, title="New title")
        meeting.refresh_from_db()
        self.assertEqual((meeting.flyer_url, self.pictures()), (first, kept))
        self.save(meeting, flyer=flyer(color="red"))
        meeting.refresh_from_db()
        self.assertNotEqual(meeting.flyer_url, first)
        self.assertEqual(len(self.pictures()), 2)
        self.assertEqual(self.client.get(first).status_code, 404)
        self.save(meeting, **{"flyer-clear": "on"})
        meeting.refresh_from_db()
        self.assertEqual((meeting.flyer.name, meeting.flyer_url, self.pictures()), ("", "", []))

    def test_unusable_files_are_refused_and_leave_nothing(self):
        for upload in (SimpleUploadedFile("a.png", b"not a picture"), SimpleUploadedFile("a.svg", b"<svg/>"), flyer(form="GIF")):
            page = self.save(status=200, flyer=upload)
            self.assertContains(page, "Choose a JPEG, PNG or WebP picture.")
        with override_settings():
            flyers.MAX_BYTES, before = 10, flyers.MAX_BYTES
            try:
                self.assertContains(self.save(status=200, flyer=flyer()), "up to 10 MB")
            finally:
                flyers.MAX_BYTES = before
        # A meeting that can't be saved doesn't leave its pictures behind.
        meeting = self.save()
        m.Meeting.objects.filter(pk=meeting.pk).update(status="archived")
        self.save(meeting, status=200, flyer=flyer())
        self.assertEqual(self.pictures(), [])

    def test_only_ticked_live_meetings_are_public(self):
        starts = timezone.now() + timedelta(days=2)
        base = {"scope": Scope.ECOSYSTEM, "created_by": self.manager, "purpose": "x", "starts": starts, "ends": starts + timedelta(hours=1)}
        for title, change in (("Private", {}), ("Draft", {"homepage": True, "status": "draft"}),
                              ("Cancelled", {"homepage": True, "cancelled": True, "status": "cancelled"}), ("Demo", {"homepage": True, "demo": True})):
            m.Meeting.objects.create(title=title, **{**base, **change})
        self.assertEqual(homepage_events(), [])
        m.Meeting.objects.create(title="Open", homepage=True, location="https://meet.example.test/x", **base)
        self.assertEqual([(row["title"], row["place"]) for row in homepage_events()], [("Open", "")])

    def test_homepage_words_and_order_follow_the_date(self):
        def add(title, day, kind="workshop"):
            start = datetime(2026, 12, day, 16, tzinfo=LAGOS)
            m.Meeting.objects.create(scope=Scope.ECOSYSTEM, created_by=self.manager, title=title, purpose="x", homepage=True,
                                     meeting_type=kind, starts=start, ends=start + timedelta(hours=2), location="Hall A1")
        for title, day in (("One", 1), ("Two", 2), ("Three", 3), ("Four", 4), ("Later", 20), ("Soon", 18)):
            add(title, day)
        first = lambda day, hour=12: homepage_events(datetime(2026, 12, day, hour, tzinfo=LAGOS))
        self.assertEqual([row["title"] for row in first(17)], ["Soon", "Later", "Four", "Three"])
        self.assertEqual([first(day)[0]["badge"] for day in (10, 17, 18)], ["Next workshop", "Tomorrow", "Today"])
        self.assertEqual((first(17)[0]["kind"], first(17)[0]["time"], first(17)[0]["day"]),
                         ("Upcoming workshop", "4\u20136\u00a0pm", "Friday 18 December 2026"))
        self.assertEqual(first(18, 19)[0]["title"], "Later")
        self.assertEqual(first(21)[0]["kind"], "Workshop")

    def test_loader_reports_then_adds_once_and_keeps_a_planned_meeting(self):
        starts = datetime(2027, 1, 9, 11, tzinfo=LAGOS)
        planned = m.Meeting.objects.create(scope=Scope.ECOSYSTEM, created_by=self.manager, title="DigiNorth Homebrew", purpose="Ours",
                                           starts=starts, ends=starts + timedelta(hours=1), online_url="https://meet.example.test/a")

        def run(*options):
            out = StringIO()
            with self.captureOnCommitCallbacks(execute=True):
                call_command("load_event_flyers", *options, stdout=out)
            return out.getvalue()

        self.assertIn("Nothing was saved", run())
        self.assertEqual((m.Meeting.objects.count(), self.pictures()), (1, []))
        self.assertContains(self.client.get("/"), "<h3>Emerging Technology meetup</h3>", count=1)  # the fixed card
        report = run("--apply")
        self.assertIn("the flyer says 10:00, the meeting says 11:00", report)
        self.assertIn("Emerging Technology meetup: new meeting on 2026-11-25 at 17:00", report)
        planned.refresh_from_db()
        self.assertEqual((planned.title, planned.purpose, planned.starts, planned.homepage), ("DigiNorth Homebrew", "Ours", starts, True))
        self.assertTrue(planned.flyer)
        run("--apply")
        self.assertEqual((m.Meeting.objects.count(), len(self.pictures()), m.Notice.objects.count()), (4, 8, 0))
        page = self.client.get("/")
        for title in ("DigiNorth Homebrew", "Practical Workshops &amp; Mixed-Team Sketches", "Behind the Click", "Emerging Technology meetup"):
            self.assertContains(page, f"<h3>{title}</h3>", count=1)
