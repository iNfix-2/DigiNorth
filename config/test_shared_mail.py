from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.test import TestCase
from django.utils import timezone

from config.accounts.models import Role, Scope
from config.operations.models import MailContact, MailFolder, MailRule, SharedMail
from config.operations.shared_mail import ADDRESS, body_text
from config.test_people import workspace

MAIL = "/dashboard/mail/"


class SharedMailTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.manager = workspace("postmaster", Role.MANAGEMENT, Scope.ECOSYSTEM)
        cls.letter = SharedMail.objects.create(key=uuid4(), folder="inbox", address="hub@example.test", subject="Saturday",
                                               body="The room is free.\nSee https://example.test/map", recipients=[ADDRESS])

    def setUp(self):
        self.client.force_login(self.manager.identity.user)

    def write(self, page="?compose=new", **data):
        return self.client.post(MAIL + page, {"key": uuid4(), "to": "hub@example.test", "subject": "Hello", "message": "Good morning", "action": "send", **data})

    def test_only_ecosystem_management_can_open_it(self):
        for name, role, scope in (("member", Role.MEMBER, Scope.ECOSYSTEM), ("academy", Role.MANAGEMENT, Scope.ACADEMY)):
            self.client.force_login(workspace(name, role, scope).identity.user)
            self.assertEqual(self.client.get(MAIL).status_code, 403)

    def test_opening_a_message_marks_it_as_read(self):
        MailContact.objects.create(name="Learning Hub", email="hub@example.test")
        listed = self.client.get(MAIL)
        self.assertContains(listed, "Learning Hub")
        self.letter.refresh_from_db()
        self.assertTrue(self.letter.unread)
        page = self.client.get(MAIL, {"item": self.letter.pk})
        self.assertContains(page, '<a href="https://example.test/map"')
        self.letter.refresh_from_db()
        self.assertFalse(self.letter.unread)

    def test_message_can_be_put_away_and_brought_back(self):
        folder = MailFolder.objects.create(name="Partners")
        for action, expected in (("archive", "archive"), ("trash", "trash"), ("restore", "inbox"), (f"move:f{folder.pk}", f"f{folder.pk}")):
            self.assertRedirects(self.client.post(f"{MAIL}?item={self.letter.pk}", {"item": self.letter.pk, "action": action}), MAIL)
            self.letter.refresh_from_db()
            self.assertEqual(self.letter.folder, expected)
        self.assertEqual(self.client.post(MAIL, {"item": self.letter.pk, "action": "move:f999"}).status_code, 400)

    def test_draft_saves_itself_and_then_sends_once(self):
        key = uuid4()
        self.assertEqual(self.write(key=key, to="hub@exa", action="autosave").json()["saved"], True)
        draft = SharedMail.objects.get(key=key)
        self.assertContains(self.client.get(MAIL, {"folder": "drafts"}), f"item={draft.pk}&amp;compose=edit")
        self.assertContains(self.write(key=key, to="hub@exa"), "Check this address: hub@exa")
        with patch("resend.Emails.send", return_value={"id": "sent-1"}) as send:
            for _ in range(2):
                self.assertRedirects(self.write(key=key), f"{MAIL}?folder=sent")
        self.assertEqual(send.call_count, 1)
        self.assertEqual(send.call_args.args[0]["to"], ["hub@example.test"])

    def test_unconfirmed_message_waits_unchanged_in_the_outbox(self):
        key = uuid4()
        with patch("resend.Emails.send", side_effect=RuntimeError("provider detail")):
            response = self.write(key=key)
        stuck = SharedMail.objects.get(key=key)
        self.assertEqual(stuck.folder, "outbox")
        self.assertRedirects(response, f"{MAIL}?folder=outbox&item={stuck.pk}&compose=edit")
        page = self.client.get(response.url)
        self.assertContains(page, "We could not confirm that this was sent")
        self.assertNotContains(page, "provider detail")
        with patch("resend.Emails.send", return_value={"id": "sent-2"}) as send:
            self.write(f"?folder=outbox&item={stuck.pk}&compose=edit", key=key, message="Changed afterwards")
        self.assertEqual(send.call_args.args[0]["text"], "Good morning")

    def test_message_can_be_scheduled(self):
        tomorrow = timezone.localtime() + timedelta(days=1)
        with patch("resend.Emails.send", return_value={"id": "later"}) as send:
            self.assertContains(self.write(scheduled="2020-01-01T10:00"), "Choose a future date and time.")
            self.assertRedirects(self.write(scheduled=f"{tomorrow:%Y-%m-%dT%H:%M}"), f"{MAIL}?folder=scheduled")
        self.assertIn("scheduled_at", send.call_args.args[0])

    def test_reply_quotes_the_words_of_an_html_email(self):
        self.letter.body = "<html><style>p{color:red}</style><p>Hello,</p><ul><li>One</li><li>Two</li></ul></html>"
        self.letter.cc = ["dean@example.test", ADDRESS]
        self.letter.save()
        form = self.client.get(MAIL, {"item": self.letter.pk, "compose": "replyall"}).context["form"]
        self.assertEqual((form["to"].value(), form["cc"].value(), form["subject"].value()), ("hub@example.test", "dean@example.test", "Re: Saturday"))
        self.assertTrue(form["message"].value().endswith("wrote:\n\nHello,\n\n• One\n• Two"))

    def test_html_becomes_words_and_plain_text_stays_as_it_is(self):
        self.assertEqual(body_text("<div>Hi</div><div>there</div><div><br></div><div>Bye</div>"), "Hi\nthere\n\nBye")
        self.assertEqual(body_text('<p><a href="https://a.test/x">Open</a></p><script>bad()</script>'), "Open (https://a.test/x)")
        self.assertEqual(body_text("5 < 6 and <b> is a tag"), "5 < 6 and <b> is a tag")
        self.letter.body = "<p>&lt;script&gt;alert(1)&lt;/script&gt;</p>"
        self.letter.save()
        self.assertNotContains(self.client.get(MAIL, {"item": self.letter.pk}), "<script>alert(1)")

    def test_contacts_folders_rules_and_calendar(self):
        self.assertRedirects(self.client.post(f"{MAIL}?tool=contacts", {"name": "Grace", "email": "grace@example.test"}), f"{MAIL}?tool=contacts")
        self.assertContains(self.client.post(f"{MAIL}?tool=contacts", {"name": "Again", "email": "grace@example.test"}), "You already have a contact with this address.")
        self.assertContains(self.client.get(f"{MAIL}?tool=rules"), "Make a folder first")
        self.client.post(f"{MAIL}?tool=folders", {"name": "Schools"})
        folder = MailFolder.objects.get()
        self.client.post(f"{MAIL}?tool=rules", {"sender": "hub@example.test", "target": folder.pk})
        self.assertContains(self.client.get(f"{MAIL}?tool=rules"), "Goes to Schools")
        SharedMail.objects.filter(pk=self.letter.pk).update(folder=f"f{folder.pk}")
        self.client.post(f"{MAIL}?tool=folders&edit={folder.pk}", {"action": "remove"})
        self.letter.refresh_from_db()
        self.assertEqual((self.letter.folder, MailRule.objects.count()), ("archive", 0))
        when = {"title": "Visit", "starts": "2030-05-06T10:00", "ends": "2030-05-07T09:00", "location": ""}
        self.assertContains(self.client.post(f"{MAIL}?tool=calendar", {**when, "ends": "2030-05-06T09:00"}), "Choose an end time after the start.")
        self.client.post(f"{MAIL}?tool=calendar", when)
        month = self.client.get(f"{MAIL}?tool=calendar&month=2030-05").context["grid"]["weeks"]
        self.assertEqual([day.day for week in month for day, inside, events in week if events], [6, 7])
        for strange in ("0001-01", "9999-12", "nonsense"):
            self.assertEqual(self.client.get(MAIL, {"tool": "calendar", "month": strange}).status_code, 200)
