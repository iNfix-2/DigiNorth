"""Phone alerts asked for at the right moment: the server says which phones it can reach, and counts the answers."""
import os
import tempfile
from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from config.behaviour import measures
from config.behaviour.models import Event
from config.mobile import tests as mobile_tests
from config.mobile.models import DeviceSession, PushReceipt
from config.operations.models import Notice

APPLE = ("APNS_TEAM_ID", "APNS_KEY_ID", "APNS_KEY_FILE", "APNS_TOPIC")


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class PhoneAlerts(TestCase):
    setUp = mobile_tests.Mobile.setUp
    login = mobile_tests.Mobile.login
    api = mobile_tests.Mobile.api

    def no_alerts(self):
        names = ("GOOGLE_APPLICATION_CREDENTIALS",) + APPLE
        return patch.dict(os.environ, {name: "" for name in names})

    def test_me_says_which_phones_can_get_alerts(self):
        with self.no_alerts():
            self.assertEqual(self.api(self.a, "me")["alerts"], {"android": False, "ios": False})
        with tempfile.NamedTemporaryFile() as key, self.no_alerts():
            # A Firebase setting that points nowhere is not enough.
            os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = key.name + ".missing"
            self.assertEqual(self.api(self.a, "me")["alerts"], {"android": False, "ios": False})
            os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = key.name
            self.assertEqual(self.api(self.a, "me")["alerts"], {"android": True, "ios": False})
            # Apple needs all four settings and the key file.
            os.environ.update(APNS_TEAM_ID="T", APNS_KEY_ID="K", APNS_TOPIC="net.diginorth.mobile")
            self.assertFalse(self.api(self.a, "me")["alerts"]["ios"])
            os.environ["APNS_KEY_FILE"] = key.name
            self.assertEqual(self.api(self.a, "me")["alerts"], {"android": True, "ios": True})

    def test_the_answers_are_counted_once_a_day(self):
        for answer in ("shown", "yes", "allowed"):
            self.assertEqual(set(self.api(self.a, "alerts/ask", {"moment": "post", "answer": answer})), {"ok", "at"})
        # The same answer again on the same day changes nothing; a different moment is its own count.
        self.api(self.a, "alerts/ask", {"moment": "post", "answer": "shown"})
        self.api(self.a, "alerts/ask", {"moment": "join", "answer": "shown"})
        rows = Event.objects.filter(kind="alert_ask").order_by("pk")
        self.assertEqual([r.detail for r in rows], ["post:shown:android", "post:yes:android", "post:allowed:android", "join:shown:android"])
        self.assertTrue(all(r.workspace_id == self.member.pk for r in rows))
        # Only the known moments and answers.
        self.api(self.a, "alerts/ask", {"moment": "home", "answer": "shown"}, status=422)
        self.api(self.a, "alerts/ask", {"moment": "post", "answer": "maybe"}, status=422)
        self.assertEqual(Event.objects.filter(kind="alert_ask").count(), 4)
        # No sign-in, no count.
        self.client.post("/api/mobile/v1/alerts/ask", {"moment": "post", "answer": "shown"}, content_type="application/json")
        self.assertEqual(Event.objects.filter(kind="alert_ask").count(), 4)

    def test_behavioural_intelligence_shows_phone_alerts(self):
        start, end = timezone.now() - timedelta(days=7), timezone.now() + timedelta(minutes=1)
        self.api(self.a, "alerts/ask", {"moment": "post", "answer": "shown"})
        self.api(self.a, "alerts/ask", {"moment": "post", "answer": "yes"})
        self.api(self.a, "alerts/ask", {"moment": "post", "answer": "allowed"})
        self.api(self.c, "alerts/ask", {"moment": "join", "answer": "shown"})
        self.api(self.c, "alerts/ask", {"moment": "join", "answer": "later"})
        self.api(self.a, "device", {"token": "phone-token-1"})
        phone = DeviceSession.objects.get(push_token="phone-token-1")
        notice = Notice.objects.create(workspace=self.member, module="community", kind="comment", target=1, event_key="community:comment:1:1",
                                       title="Someone replied")
        PushReceipt.objects.create(notice=notice, session=phone, sent=timezone.now())
        figures = measures.phone_alerts({self.member.pk, self.lead.pk}, start, end)
        self.assertEqual(figures, {"phones": 2, "alerts_on": 1, "shown": 2, "yes": 1, "later": 1, "allowed": 1, "refused": 0,
                                   "failed": 0, "sent": 1})
        self.client.force_login(self.staff.identity.user)
        page = self.client.get(reverse("behaviour"), {"tab": "communication"})
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "Phone alerts")
        self.assertContains(page, "Asked about alerts")

