"""Incoming mail in DigiNorth Mail shows the sender's own design, made safe, and older mail gets its design back."""
from io import StringIO
from unittest.mock import patch
from uuid import uuid4

from django.core.management import call_command
from django.test import TestCase, override_settings

from config.accounts.models import Role, Scope
from config.operations.models import SharedMail
from config.operations.shared_mail import ADDRESS, receive
from config.test_people import workspace

API = "/dashboard/mail/api/"
DESIGNED = ('<html><head><style>.x{color:red}</style><script>alert(1)</script></head><body>'
            '<table width="600" style="background:#f3f6fb"><tr><td style="padding:24px;color:#0b1e3c">'
            '<img src="https://diginorth.net/static/logo.png" alt="DigiNorth" onerror="alert(2)">'
            '<h2 style="color:#0059dd">New public application</h2><p>A new application arrived.</p>'
            '<a href="javascript:alert(3)">Bad link</a> <a href="https://diginorth.net/portal/queue/" style="background:#0059dd;color:#fff">Review it</a>'
            '<form action="https://evil.test/"><input name="password"></form><iframe src="https://evil.test/"></iframe>'
            '</td></tr></table></body></html>')


class Found:
    def __init__(self, answer):
        self.answer = answer

    def raise_for_status(self):
        pass

    def json(self):
        return self.answer


def arrival(html="", text="Plain words", subject="New public application", sender="hello@diginorth.net"):
    return {"id": str(uuid4()), "to": [ADDRESS], "from": sender, "subject": subject, "text": text, "html": html, "headers": {}}


@override_settings(RESEND_API_KEY="re_test_only")
class IncomingDesignTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.manager = workspace("postmaster", Role.MANAGEMENT, Scope.ECOSYSTEM)

    def setUp(self):
        self.client.force_login(self.manager.identity.user)

    def arrive(self, answer):
        with patch("config.operations.shared_mail.requests.get", return_value=Found(answer)):
            receive({"to": [ADDRESS], "email_id": answer["id"]})
        return SharedMail.objects.get(key=answer["id"])

    def test_a_designed_email_keeps_its_design_without_anything_unsafe(self):
        mail = self.arrive(arrival(DESIGNED))
        self.assertTrue(mail.compose.get("incoming"))
        self.assertEqual(mail.body, "Plain words")
        for unsafe in ("<script", "alert(", "onerror", "javascript:", "<form", "<input", "<iframe", "evil.test"):
            self.assertNotIn(unsafe, mail.html)
        self.assertIn('<img src="https://diginorth.net/static/logo.png"', mail.html)
        self.assertIn("background:#0059dd", mail.html)
        data = self.client.get(f"{API}message/{mail.pk}/").json()
        self.assertTrue(data["designed"])
        self.assertEqual(data["fields"], [])
        page = self.client.get(f"{API}message/{mail.pk}/html/").json()["html"]
        self.assertIn("<head>", page)
        self.assertIn("Content-Security-Policy", page)
        self.assertIn("default-src 'none'", page)
        self.assertIn("New public application", page)
        # It is the sender's design, not wrapped in ours.
        self.assertNotIn("dn-paper", page)
        self.assertNotIn("alert(", page)

    def test_plain_text_mail_still_shows_its_words(self):
        mail = self.arrive(arrival(html="", text="Thanks, see you Saturday."))
        self.assertEqual(mail.html, "")
        self.assertFalse(self.client.get(f"{API}message/{mail.pk}/").json()["designed"])
        self.assertEqual(self.client.get(f"{API}message/{mail.pk}/html/").status_code, 404)

    def test_older_mail_gets_its_design_once_and_our_own_mail_is_left_alone(self):
        older = arrival(DESIGNED)
        mail = SharedMail.objects.create(key=older["id"], folder="inbox", address="hello@diginorth.net", subject="New public application",
                                         body="Plain words", provider_id=older["id"])
        plain = arrival(html="", text="Just words")
        words = SharedMail.objects.create(key=plain["id"], folder="inbox", address="member@example.test", subject="Hi", body="Just words")
        ours = SharedMail.objects.create(key=uuid4(), folder="sent", address="member@example.test", subject="Ours", body="Ours",
                                         author=self.manager.identity, workspace=self.manager)
        answers = {older["id"]: older, plain["id"]: plain}

        def fetched(url, **kwargs):
            return Found(answers[url.rsplit("/", 1)[1]])
        with patch("config.operations.shared_mail.requests.get", side_effect=fetched) as service:
            out = StringIO()
            call_command("fill_inbox_designs", "--dry-run", stdout=out)
            self.assertIn("Would give 1 message their design. Plain words only: 1.", out.getvalue())
            mail.refresh_from_db()
            self.assertEqual(mail.html, "")
            call_command("fill_inbox_designs", stdout=StringIO())
            mail.refresh_from_db()
            self.assertTrue(mail.compose.get("incoming"))
            self.assertIn("New public application", mail.html)
            self.assertEqual(mail.body, "Plain words")
            asked = service.call_count
            out = StringIO()
            call_command("fill_inbox_designs", stdout=out)
            self.assertIn("Gave 0 messages", out.getvalue())
            self.assertEqual(service.call_count, asked + 1)  # only the plain one is asked about again
        words.refresh_from_db()
        ours.refresh_from_db()
        self.assertEqual(words.html, "")
        self.assertEqual(ours.html, "")
        self.assertNotIn("incoming", ours.compose)

    def test_a_mail_service_failure_skips_that_message_only(self):
        first = SharedMail.objects.create(key=uuid4(), folder="inbox", address="a@example.test", subject="A", body="A")
        with patch("config.operations.shared_mail.requests.get", side_effect=OSError("down")):
            out = StringIO()
            call_command("fill_inbox_designs", stdout=out)
        self.assertIn(f"#{first.pk} could not be fetched", out.getvalue())
        self.assertIn("Could not fetch: 1.", out.getvalue())
