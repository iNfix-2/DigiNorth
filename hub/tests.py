from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import DailyClockIn


@override_settings(HUB_TIME_ZONE="Africa/Lagos")
class HubHomeTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(
            username="member",
            email="member@example.com",
            password="safe-test-password-123",
            first_name="Amina",
            last_name="Yusuf",
        )

    def test_home_requires_member_authentication(self):
        response = self.client.get(reverse("hub:home"))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(reverse("hub:login")))
        self.assertIn("next=", response.url)

    def test_member_login_page_is_not_staff_login(self):
        response = self.client.get(reverse("hub:login"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Sign in to DigiNorth Hub")
        self.assertContains(response, "Email or username")
        self.assertNotContains(response, "Staff sign in")
        self.assertNotContains(response, "Ecosystem Command")

    def test_member_can_login_with_email(self):
        response = self.client.post(
            reverse("hub:login"),
            {
                "identifier": "member@example.com",
                "password": "safe-test-password-123",
            },
        )
        self.assertRedirects(response, reverse("hub:home"))

    def test_member_can_login_with_username(self):
        response = self.client.post(
            reverse("hub:login"),
            {
                "identifier": "member",
                "password": "safe-test-password-123",
            },
        )
        self.assertRedirects(response, reverse("hub:home"))

    def test_authenticated_member_can_open_home_without_optional_data(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("hub:home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "What are you")
        self.assertContains(response, "No current project yet")

    def test_clock_in_requires_post(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("hub:clock_in"))
        self.assertEqual(response.status_code, 405)
        self.assertEqual(DailyClockIn.objects.count(), 0)

    def test_clock_in_requires_member_authentication(self):
        response = self.client.post(reverse("hub:clock_in"))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(reverse("hub:login")))
        self.assertEqual(DailyClockIn.objects.count(), 0)

    def test_clock_in_creates_one_record_per_day(self):
        self.client.force_login(self.user)
        first = self.client.post(reverse("hub:clock_in"))
        second = self.client.post(reverse("hub:clock_in"))

        self.assertEqual(first.status_code, 302)
        self.assertEqual(second.status_code, 302)
        self.assertEqual(DailyClockIn.objects.filter(user=self.user).count(), 1)
        record = DailyClockIn.objects.get(user=self.user)
        self.assertIsNotNone(record.clocked_in_at)
        self.assertEqual(record.source, "web")

    def test_ajax_clock_in_is_idempotent(self):
        self.client.force_login(self.user)
        first = self.client.post(
            reverse("hub:clock_in"),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        second = self.client.post(
            reverse("hub:clock_in"),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(first.status_code, 200)
        self.assertTrue(first.json()["created"])
        self.assertFalse(second.json()["created"])
        self.assertEqual(DailyClockIn.objects.filter(user=self.user).count(), 1)

    def test_two_members_can_clock_in_same_day(self):
        User = get_user_model()
        second_user = User.objects.create_user(
            username="member-two",
            email="two@example.com",
            password="safe-test-password-456",
        )

        self.client.force_login(self.user)
        self.client.post(reverse("hub:clock_in"))
        self.client.force_login(second_user)
        self.client.post(reverse("hub:clock_in"))

        self.assertEqual(DailyClockIn.objects.count(), 2)
