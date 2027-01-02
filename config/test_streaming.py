import importlib
import sys
from unittest import skipIf
from unittest.mock import AsyncMock, patch

from django.test import TestCase, override_settings
from django.urls import reverse

from config.accounts.models import Role
from config.people.models import Membership
from config.streaming import views
from config.test_people import workspace

try:
    from livekit import api
except ImportError:  # the media library is optional; these tests need it, the ones below do not
    api = None

LIVE = dict(LIVE_ENABLED=True, LIVEKIT_API_KEY="test", LIVEKIT_API_SECRET="a" * 40, LIVEKIT_URL="wss://test.invalid")


@skipIf(api is None, "the livekit-api library is not installed")
@override_settings(LIVE_ENABLED=True, LIVEKIT_API_KEY="test", LIVEKIT_API_SECRET="a" * 40,
                   LIVEKIT_URL="wss://test.invalid", PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class StreamingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.host = workspace("teacher", Role.MANAGEMENT)
        cls.viewer = workspace("student", Role.MEMBER)
        Membership.objects.get_or_create(identity=cls.viewer.identity, scope=cls.viewer.scope)

    def setUp(self):
        self.url = reverse("live-access")
        self.client.force_login(self.viewer.identity.user)

    @patch("config.streaming.views.api.LiveKitAPI")
    def test_repeated_requests_stop_before_media_rpc(self, service):
        with patch("config.streaming.views.within_limit", return_value=False):
            self.assertEqual(self.client.post(self.url, {"action": "list"}).status_code, 429)
        service.assert_not_called()

    def test_permissions(self):
        watch = self.client.get(reverse("live-watch"))
        self.assertContains(watch, 'data-mode="member"')
        self.assertIn("script-src 'self' 'nonce-", watch["Content-Security-Policy"])
        self.assertIn('data-runner-nonce="', watch.content.decode())
        self.assertEqual(watch["Permissions-Policy"],
                         "camera=(), microphone=(), display-capture=()")
        self.assertEqual(self.client.get(reverse("live-studio")).status_code, 403)
        for action in ("start", "end"):
            self.assertEqual(self.client.post(self.url, {"action": action, "title": "Test"}).status_code, 403)
        Membership.objects.filter(identity=self.viewer.identity).update(status="inactive")
        self.assertEqual(self.client.post(self.url, {"action": "list"}).status_code, 403)

    @override_settings(LIVE_ENABLED=False)
    def test_disabled(self):
        self.assertEqual(self.client.get(reverse("live-watch")).status_code, 404)

    @patch("config.streaming.views.api.LiveKitAPI")
    def test_scope_publisher_and_viewer(self, service):
        rpc = AsyncMock()
        service.return_value.__aenter__.return_value.room = rpc
        rpc.list_rooms.return_value = api.ListRoomsResponse(rooms=[
            api.Room(name="dn-academy-1-active", metadata="Workshop", num_publishers=1),
            api.Room(name="dn-ecosystem-1-other", num_publishers=1),
            api.Room(name="dn-academy-1-idle", num_publishers=0),
        ])
        visible = self.client.post(self.url, {"action": "list"}).json()
        self.assertEqual(visible["sessions"], [{"id": "dn-academy-1-active", "title": "Workshop"}])
        self.assertEqual(self.client.post(self.url, {"action": "check", "room": "dn-academy-1-active"}).json(),
                         {"active": True})
        self.assertEqual(self.client.post(self.url, {"action": "check", "room": "dn-academy-1-idle"}).json(),
                         {"active": False})
        for room in ("dn-ecosystem-1-other", "dn-academy-1-idle"):
            self.assertEqual(self.client.post(self.url, {"action": "join", "room": room}).status_code, 404)
        verifier = api.TokenVerifier("test", "a" * 40)
        data = self.client.post(self.url, {"action": "join", "room": "dn-academy-1-active"}).json()
        grants = verifier.verify(data["token"]).video
        self.assertFalse(grants.can_publish)
        self.assertFalse(grants.can_publish_data)
        self.assertTrue(grants.can_subscribe)
        self.assertEqual(grants.room, "dn-academy-1-active")
        self.client.force_login(self.host.identity.user)
        studio = self.client.get(reverse("live-studio"))
        self.assertContains(studio, 'data-mode="host"')
        self.assertEqual(studio["Permissions-Policy"],
                         "camera=(self), microphone=(self), display-capture=(self)")
        data = self.client.post(self.url, {"action": "start", "title": "Lesson"}).json()
        self.assertTrue(verifier.verify(data["token"]).video.can_publish)
        self.assertEqual(self.client.post(self.url, {"action": "end", "room": "dn-academy-999-other"}).status_code, 403)
        self.assertTrue(self.client.post(self.url, {"action": "end", "room": data["room"]}).json()["ended"])
        rpc.delete_room.assert_awaited_once()

    @patch("config.streaming.views.api.LiveKitAPI")
    def test_mobile_bearer(self, service):
        rpc = AsyncMock()
        service.return_value.__aenter__.return_value.room = rpc
        rpc.list_rooms.return_value = api.ListRoomsResponse(rooms=[
            api.Room(name="dn-academy-1-active", metadata="Workshop", num_publishers=1)])
        base = "/api/mobile/v1/"
        self.assertEqual(self.client.get(base + "live").status_code, 401)
        token = self.client.post(base + "login", {
            "email": self.viewer.identity.email, "password": "unused-test-password", "platform": "android",
        }, content_type="application/json").json()["token"]
        auth = {"HTTP_AUTHORIZATION": "Bearer " + token}
        room = self.client.get(base + "live", **auth).json()["sessions"][0]["id"]
        data = self.client.get(base + "live", {"room": room}, **auth).json()
        self.assertFalse(api.TokenVerifier("test", "a" * 40).verify(data["token"]).video.can_publish)


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class LiveStaysOffTests(TestCase):
    """What go-live puts on diginorth.net: the code without the three LiveKit settings. Members and management see
    nothing new, and the site runs whether or not the media library is installed."""

    @classmethod
    def setUpTestData(cls):
        cls.host = workspace("teacher", Role.MANAGEMENT)
        cls.viewer = workspace("student", Role.MEMBER)
        Membership.objects.get_or_create(identity=cls.viewer.identity, scope=cls.viewer.scope)

    def pages_say_nothing(self):
        self.client.force_login(self.viewer.identity.user)
        self.assertNotContains(self.client.get(reverse("dashboard")), "Live sessions")
        for page in (reverse("live-watch"), reverse("live-studio")):
            self.assertEqual(self.client.get(page).status_code, 404)
        self.assertEqual(self.client.post(reverse("live-access"), {"action": "list"}).status_code, 404)
        self.client.force_login(self.host.identity.user)
        self.assertNotContains(self.client.get(reverse("dashboard")), "Live studio")
        self.assertEqual(self.client.post(reverse("live-access"), {"action": "start", "title": "Lesson"}).status_code, 404)

    def test_off_without_the_settings(self):
        self.assertFalse(views.live_on())
        self.pages_say_nothing()

    def test_the_site_starts_without_the_media_library(self):
        # As on a server where livekit-api is not installed: the views still load, and with every setting present
        # Live stays off instead of the whole site failing to start.
        blocked = ("aiohttp", "livekit", "livekit.api")
        saved = {name: sys.modules.get(name) for name in blocked}
        try:
            for name in blocked:
                sys.modules[name] = None
            module = importlib.reload(views)
            self.assertIsNone(module.api)
            self.assertEqual(module.SERVICE_ERRORS, ())
            with override_settings(**LIVE):
                self.assertFalse(module.live_on())
                self.pages_say_nothing()
        finally:
            for name, value in saved.items():
                if value is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = value
            importlib.reload(views)

    @skipIf(api is None, "the livekit-api library is not installed")
    def test_menus_show_only_when_on(self):
        with override_settings(**LIVE):
            self.assertTrue(views.live_on())
            self.client.force_login(self.viewer.identity.user)
            self.assertContains(self.client.get(reverse("dashboard")), "Live sessions")
            self.client.force_login(self.host.identity.user)
            self.assertContains(self.client.get(reverse("dashboard")), "Live studio")


class BrowserLibraryTests(TestCase):
    def test_source_map_is_there_when_the_bundle_names_one(self):
        # collectstatic with ManifestStaticFilesStorage (as on diginorth.net) follows the bundle's sourceMappingURL and
        # stops if the file is missing. streaming-engine/install-client.sh copies both.
        from pathlib import Path
        bundle = Path(__file__).resolve().parent / "static/live/vendor/livekit-client.umd.js"
        if not bundle.exists():
            self.skipTest("the browser library is not installed (streaming-engine/install-client.sh)")
        named = [line.split("=", 1)[1].strip() for line in bundle.read_text(encoding="utf-8").splitlines()[-3:]
                 if line.startswith("//# sourceMappingURL=")]
        for name in named:
            self.assertTrue((bundle.parent / name).exists(), f"{name} is missing")


class SessionCheckTests(TestCase):
    def test_a_viewer_stays_under_the_check_limit(self):
        # room.js asks the site whether a session is still on only while the instructor is missing, and at most every
        # CHECK_EVERY ms. Over a whole throttle window that must stay under the "check" limit, or the safety net would
        # stop quietly (it did at every 3 seconds: 300 asks against 60).
        import re
        from pathlib import Path
        from config.accounts.throttle import WINDOW
        script = (Path(__file__).resolve().parent / "static/live/room.js").read_text(encoding="utf-8")
        every = int(re.search(r"const CHECK_EVERY = (\d+);", script).group(1))
        self.assertLess(WINDOW.total_seconds() * 1000 / every, views.LIMITS["check"])
        poll = re.search(r"setInterval\(async \(\) => \{\n(.*?)\n\}, (\w+)\);", script, re.S)
        self.assertIsNotNone(poll)
        self.assertEqual(poll.group(2), "CHECK_EVERY")
        self.assertIn('access("check"', poll.group(1))
        self.assertIn("instructorHere()", poll.group(1).splitlines()[0])
