"""The DigiNorth Mail workspace: the page, its requests, and sending.

Nothing here reaches the mail service: every test that sends replaces resend.Emails.send.
"""
import json
from datetime import timedelta
from io import BytesIO
from unittest.mock import patch
from uuid import uuid4

import resend
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image

from config.accounts.models import Role, Scope
from config.operations import mail_delivery as D
from config.operations import models as m
from config.operations.mail_html import clean, outgoing
from config.operations.models import MailDelivery, MailFile, MailFolder, MailSnippet, MailTemplate, SharedMail
from config.operations.shared_mail import ADDRESS, body_text, receive
from config.people.models import Capability, Membership, ProgramReference, WorkspaceGrant
from config.test_people import workspace

MAIL = "/dashboard/mail/"
API = "/dashboard/mail/api/"
S = MailDelivery.Status
FIRST = ["Amina", "Musa", "Fatima", "Yusuf", "Hauwa", "Sani"]


def chip(name, label="Field"):
    return f'<span class="dn-field" data-field="{name}">{label}</span>'


def refused(*args, **kwargs):
    raise resend.exceptions.ResendError(code=422, error_type="validation_error", message="Refused", suggested_action="")


@override_settings(RESEND_API_KEY="re_test_only", MAIL_QUEUE_INLINE=True, MAIL_SEND_INTERVAL=0)
class MailWorkspaceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.manager = workspace("postmaster", Role.MANAGEMENT, Scope.ECOSYSTEM)
        for capability in Capability.values:
            WorkspaceGrant.objects.create(workspace=cls.manager, capability=capability)
        cls.members = []
        for first in FIRST:
            role = workspace(first.lower(), Role.MEMBER, Scope.ECOSYSTEM)
            role.identity.user.first_name = first
            role.identity.user.save(update_fields=["first_name"])
            cls.members.append(role)
        program = ProgramReference.objects.create(scope=Scope.ECOSYSTEM, name="Software Development")
        version = m.ProgramVersion.objects.create(program=program, number=1, objectives="Build software.", active=True)
        today = timezone.localdate()
        cls.cohort = m.Cohort.objects.create(scope=Scope.ECOSYSTEM, created_by=cls.manager, title="Cohort A", version=version,
                                             starts=today - timedelta(days=10), ends=today + timedelta(days=60), capacity=20, status="active")
        cls.due = timezone.now() + timedelta(days=5)
        cls.tasks = []
        for index, role in enumerate(cls.members):
            member = Membership.objects.get(identity=role.identity, scope=Scope.ECOSYSTEM)
            enrolment = m.Enrollment.objects.create(cohort=cls.cohort, member=member)
            # Four still owe the work; two have handed it in.
            status = m.Task.Status.ASSIGNED if index < 4 else m.Task.Status.SUBMITTED
            cls.tasks.append(m.Task.objects.create(scope=Scope.ECOSYSTEM, created_by=cls.manager, title="Build a sign-up page", assignee=role,
                                                   due=cls.due, status=status, cohort=cls.cohort, enrollment=enrolment))
        cls.pending = f"task:{cls.tasks[0].pk}:pending"
        cls.letter = SharedMail.objects.create(key=uuid4(), folder="inbox", address="hub@example.test", subject="Saturday",
                                               body="The room is free.", recipients=[ADDRESS])

    def setUp(self):
        self.client.force_login(self.manager.identity.user)

    def post(self, path, data=None):
        return self.client.post(API + path, json.dumps(data or {}), content_type="application/json")

    def draft(self, to=(), html="<p>Good morning</p>", subject="Hello", cc=(), key=None, version=None, **compose):
        data = {"key": str(key or uuid4()), "subject": subject, "html": html,
                "compose": {"recipients": {"to": list(to), "cc": list(cc), "bcc": []}, **compose}}
        if version is not None:
            data["version"] = version
        return self.post("draft/", data)

    def send(self, pk, **extra):
        report = self.post(f"draft/{pk}/review/").json()
        return self.post(f"draft/{pk}/send/", {"fingerprint": report["fingerprint"], **extra})

    # Access and the mailbox itself
    def test_only_ecosystem_management_can_use_it(self):
        for name, role, scope in (("member", Role.MEMBER, Scope.ECOSYSTEM), ("academy", Role.MANAGEMENT, Scope.ACADEMY)):
            self.client.force_login(workspace(name, role, scope).identity.user)
            self.assertEqual(self.client.get(MAIL).status_code, 403)
            answer = self.client.get(API + "folders/")
            self.assertEqual(answer.status_code, 403)
            self.assertEqual(answer.json()["error"], "You do not have access to the shared mailbox.")

    def test_page_opens_and_reading_marks_a_message_read(self):
        self.assertContains(self.client.get(MAIL), "mailroom")
        rows = self.client.get(API + "list/", {"folder": "inbox"}).json()
        self.assertIn(self.letter.pk, [row["id"] for row in rows.get("items") or rows.get("rows") or rows.get("messages")])
        self.client.get(f"{API}message/{self.letter.pk}/", {"peek": "1"})
        self.letter.refresh_from_db()
        self.assertTrue(self.letter.unread)
        self.assertEqual(self.client.get(f"{API}message/{self.letter.pk}/").json()["subject"], "Saturday")
        self.letter.refresh_from_db()
        self.assertFalse(self.letter.unread)

    def test_message_can_be_put_away_and_brought_back(self):
        folder = MailFolder.objects.create(name="Partners")
        for action, target, expected in (("archive", "", "archive"), ("trash", "", "trash"), ("restore", "", "inbox"), ("move", f"f{folder.pk}", f"f{folder.pk}")):
            self.assertEqual(self.post(f"message/{self.letter.pk}/act/", {"action": action, "target": target}).status_code, 200)
            self.letter.refresh_from_db()
            self.assertEqual(self.letter.folder, expected)
        self.assertEqual(self.post(f"message/{self.letter.pk}/act/", {"action": "move", "target": "f999"}).status_code, 400)

    # Drafts
    def test_draft_saves_in_the_background_and_refuses_an_older_copy(self):
        key = uuid4()
        first = self.draft(to=[self.pending], key=key).json()
        self.assertEqual((first["version"], first["total"]), (1, 4))
        saved = self.client.get(f"{API}draft/{first['id']}/").json()
        self.assertEqual(saved["compose"]["recipients"]["to"], [self.pending])
        self.assertEqual(saved["compose"]["labels"][self.pending]["label"], "Build a sign-up page")
        self.assertEqual(self.draft(to=[self.pending], key=key, version=1, subject="Changed").json()["version"], 2)
        stale = self.draft(to=[self.pending], key=key, version=1, subject="From another window")
        self.assertEqual(stale.status_code, 409)
        self.assertTrue(stale.json()["conflict"])
        self.assertEqual(SharedMail.objects.get(key=key).subject, "Changed")

    def test_audience_counts_each_person_once_and_flags_bad_addresses(self):
        amina = self.members[0].identity.email
        result = self.post("audience/", {"recipients": {"to": [self.pending, f"e:{amina}"], "cc": [], "bcc": ["e:not-an-address"]}}).json()
        self.assertEqual(result["total"], 4)
        self.assertEqual(result["duplicates"], 1)
        self.assertEqual(result["invalid"], ["not-an-address"])
        people = self.post("audience/", {"expand": self.pending}).json()
        self.assertEqual(people["count"], 4)
        found = self.client.get(API + "people/", {"q": "sign-up"}).json()
        self.assertIn(self.pending, json.dumps(found))

    def test_the_audience_directory_is_a_group_category_without_people_who_opted_out(self):
        rows = {}
        for name, email, source in (("Ada Obi", "ada@example.test", "AFIT outreach"), ("Bola Musa", "bola@example.test", "AFIT outreach"),
                                    ("Chidi Eze", "chidi@example.test", "Kaduna Poly"), ("Dayo Ade", "dayo@example.test", "AFIT outreach")):
            rows[email] = m.MailContact.objects.create(name=name, email=email)
            m.ContactAcquisition.objects.create(contact=rows[email], source=source)
        m.OutreachOptOut.objects.create(email="dayo@example.test")
        saved = m.SavedMailAudience.objects.create(name="Clicked, not registered", metric="clicked", source_label="December invite")
        saved.contacts.add(rows["bola@example.test"], rows["dayo@example.test"])
        root = self.client.get(API + "groups/").json()["rows"]
        self.assertIn("audience", [row.get("open") for row in root])
        inside = {row["label"]: row for row in self.client.get(API + "groups/", {"parent": "audience"}).json()["rows"]}
        self.assertEqual(inside["All contacts"]["count"], 3)          # Dayo asked to stop
        self.assertEqual(inside["Not contacted yet"]["count"], 3)
        self.assertEqual({inside["By source"]["open"], inside["Saved audiences"]["open"]}, {"audience:sources", "audience:saved"})
        by_source = {row["label"]: row for row in self.client.get(API + "groups/", {"parent": "audience:sources"}).json()["rows"]}
        self.assertEqual((by_source["AFIT outreach"]["count"], by_source["Kaduna Poly"]["count"]), (2, 1))
        listed = self.client.get(API + "groups/", {"parent": "audience:saved"}).json()["rows"]
        self.assertEqual((listed[0]["token"], listed[0]["count"]), (f"audience:saved:{saved.pk}", 1))
        people = self.post("audience/", {"expand": by_source["AFIT outreach"]["token"]}).json()
        self.assertEqual([row["email"] for row in people["people"]], ["ada@example.test", "bola@example.test"])
        total = self.post("audience/", {"recipients": {"to": ["audience:all", f"e:{self.members[0].identity.email}"], "cc": [], "bcc": []}}).json()
        self.assertEqual(total["total"], 4)
        found = json.dumps(self.client.get(API + "people/", {"q": "AFIT"}).json())
        self.assertIn("Contacts from AFIT outreach", found)
        self.assertEqual(self.post("audience/", {"expand": "audience:saved:999"}).json()["count"], 0)

    def test_names_typed_all_small_or_all_capitals_are_shown_properly(self):
        from config.engage.emails import first_name
        from config.operations.mail_fields import tidy_name
        self.assertEqual([tidy_name(n) for n in ("divine Ohien", "MUDI BELLO DANIEL ENEOJO", "ukpono-abasi", "McDonald O'Neil", "")],
                         ["Divine Ohien", "Mudi Bello Daniel Eneojo", "Ukpono-abasi", "McDonald O'Neil", ""])
        self.assertEqual((first_name(name="EMONOMEN BARNABAS"), first_name(name="divine")), ("Emonomen", "Divine"))
        user = self.members[1].identity.user
        user.first_name, user.last_name = "MUSA", "DANJUMA"
        user.save(update_fields=["first_name", "last_name"])
        pk = self.draft(to=[f"p:{self.members[1].identity.pk}"], html=f"<p>Dear {chip('first_name')} ({chip('full_name')}),</p>").json()["id"]
        preview = self.post(f"draft/{pk}/preview/", {"email": self.members[1].identity.email}).json()
        self.assertIn("Dear Musa (Musa Danjuma),", preview["html"])

    # Sending
    def test_personal_fields_send_one_private_email_each_and_only_once(self):
        html = f"<p>Dear {chip('first_name')},</p><p>{chip('task_title')} is due on {chip('due_date')}.</p>"
        pk = self.draft(to=[self.pending, f"e:{self.members[0].identity.email}"], html=html, subject=f"Reminder: {chip('task_title')}").json()["id"]
        report = self.post(f"draft/{pk}/review/").json()
        self.assertEqual((report["mode"], report["emails"], report["duplicates"], report["issues"]), ("individual", 4, 1, []))
        preview = self.post(f"draft/{pk}/preview/", {"email": self.members[1].identity.email}).json()
        self.assertIn("Dear Musa,", preview["html"])
        self.assertEqual(preview["subject"], "Reminder: Build a sign-up page")
        with patch("resend.Emails.send", return_value={"id": "re-1"}) as sent:
            self.assertEqual(self.post(f"draft/{pk}/send/", {"fingerprint": report["fingerprint"]}).json()["done"], "Sending 4 emails.")
            again = self.post(f"draft/{pk}/send/", {"fingerprint": report["fingerprint"]})
        self.assertEqual(sent.call_count, 4)
        self.assertEqual((again.status_code, again.json()["repeat"]), (200, True))
        payloads = [call.args[0] for call in sent.call_args_list]
        self.assertEqual(sorted(p["to"][0].split()[0] for p in payloads), ["Amina", "Fatima", "Musa", "Yusuf"])
        self.assertTrue(all(len(p["to"]) == 1 and "cc" not in p and "bcc" not in p for p in payloads))
        self.assertTrue(all(f"Dear {p['to'][0].split()[0]}," in p["html"] for p in payloads))
        keys = {call.args[1]["idempotency_key"] for call in sent.call_args_list}
        self.assertEqual(len(keys), 4)
        mail = SharedMail.objects.get(pk=pk)
        self.assertEqual((mail.folder, mail.individual, mail.deliveries.filter(status=S.SENT).count()), ("sent", True, 4))

    def test_a_plain_conversation_keeps_to_and_cc_together(self):
        pk = self.draft(to=["e:hub@example.test", "e:dean@example.test"], cc=["e:grace@example.test"], individual=False).json()["id"]
        with patch("resend.Emails.send", return_value={"id": "re-2"}) as sent:
            self.assertEqual(self.send(pk).json()["done"], "Sending.")
        self.assertEqual(sent.call_count, 1)
        payload = sent.call_args.args[0]
        self.assertEqual((payload["to"], payload["cc"]), (["hub@example.test", "dean@example.test"], ["grace@example.test"]))
        self.assertEqual(SharedMail.objects.get(pk=pk).internet_id, payload["headers"]["Message-ID"])

    def test_missing_details_stop_the_send_until_they_are_dealt_with(self):
        key = uuid4()
        pk = self.draft(to=["e:stranger@example.test"], html=f"<p>Hi {chip('first_name')}</p>", key=key).json()["id"]
        report = self.post(f"draft/{pk}/review/").json()
        self.assertEqual([(i["field"], i["count"]) for i in report["issues"]], [("first_name", 1)])
        with patch("resend.Emails.send") as sent:
            blocked = self.post(f"draft/{pk}/send/", {"fingerprint": report["fingerprint"]})
            self.assertEqual(blocked.status_code, 400)
            self.assertIn("review", blocked.json())
            self.draft(to=["e:stranger@example.test"], html=f"<p>Hi {chip('first_name')}</p>", key=key, fallbacks={"first_name": "friend"})
            self.assertEqual(self.send(pk).status_code, 200)
        self.assertIn("Hi friend", sent.call_args.args[0]["html"])

    def test_unknown_fields_and_empty_messages_are_refused(self):
        pk = self.draft(to=["e:hub@example.test"], html="<p>Hi {{shoe_size}}</p>", subject="").json()["id"]
        problems = self.post(f"draft/{pk}/review/").json()["problems"]
        self.assertIn("Add a subject.", problems)
        self.assertTrue(any("shoe_size" in problem for problem in problems))

    def test_everyone_needs_a_clear_yes(self):
        pk = self.draft(to=["all"]).json()["id"]
        report = self.post(f"draft/{pk}/review/").json()
        self.assertTrue(report["needs_confirm"].startswith("Yes, send this to all"))
        with patch("resend.Emails.send", return_value={"id": "re-3"}) as sent:
            self.assertEqual(self.post(f"draft/{pk}/send/", {"fingerprint": report["fingerprint"]}).status_code, 400)
            self.assertEqual(sent.call_count, 0)
            self.assertEqual(self.post(f"draft/{pk}/send/", {"fingerprint": report["fingerprint"], "confirmed": True}).status_code, 200)
        self.assertEqual(sent.call_count, report["emails"])

    def test_a_change_after_the_review_shows_the_review_again(self):
        key = uuid4()
        pk = self.draft(to=["e:hub@example.test"], key=key, individual=False).json()["id"]
        report = self.post(f"draft/{pk}/review/").json()
        self.draft(to=["e:hub@example.test", "e:dean@example.test"], key=key, individual=False)
        changed = self.post(f"draft/{pk}/send/", {"fingerprint": report["fingerprint"]})
        self.assertEqual(changed.status_code, 409)
        self.assertEqual(changed.json()["review"]["total"], 2)

    def test_a_scheduled_message_checks_the_group_again_and_can_be_stopped(self):
        pk = self.draft(to=[self.pending], html=f"<p>Dear {chip('first_name')}</p>").json()["id"]
        later = (timezone.now() + timedelta(days=1)).isoformat()
        with patch("resend.Emails.send", return_value={"id": "re-4"}) as sent:
            self.assertEqual(self.send(pk, when="2020-01-01T10:00:00+01:00").status_code, 400)
            self.assertEqual(self.send(pk, when=later).json()["done"], "Scheduled 4 emails.")
            self.assertEqual(sent.call_count, 0)
            # Fatima hands in her work before the time comes.
            m.Task.objects.filter(pk=self.tasks[2].pk).update(status=m.Task.Status.SUBMITTED)
            MailDelivery.objects.filter(mail_id=pk).update(due=timezone.now() - timedelta(minutes=1))
            D.process()
        self.assertEqual(sent.call_count, 3)
        skipped = MailDelivery.objects.get(mail_id=pk, status=S.SKIPPED)
        self.assertEqual(skipped.email, self.members[2].identity.email)
        self.assertEqual(SharedMail.objects.get(pk=pk).folder, "sent")
        other = self.draft(to=["e:hub@example.test"]).json()["id"]
        self.send(other, when=later)
        self.assertEqual(self.post(f"message/{other}/cancel/").json()["folder"], "drafts")
        self.assertFalse(MailDelivery.objects.filter(mail_id=other).exists())

    def test_retry_sends_only_what_failed_and_keeps_the_key_when_unsure(self):
        pk = self.draft(to=[self.pending], html=f"<p>Dear {chip('first_name')}</p>").json()["id"]
        refused_address = self.members[1].identity.email

        def flaky(payload, options):
            if refused_address in payload["to"][0]:
                refused()
            return {"id": "re-" + options["idempotency_key"]}
        with patch("resend.Emails.send", side_effect=flaky):
            self.send(pk)
        self.assertEqual(MailDelivery.objects.get(mail_id=pk, status=S.FAILED).email, refused_address)
        # One more that we could not confirm: it keeps its request key on the retry.
        unsure = MailDelivery.objects.filter(mail_id=pk, status=S.SENT).first()
        MailDelivery.objects.filter(pk=unsure.pk).update(status=S.FAILED, uncertain=True)
        report = self.client.get(f"{API}message/{pk}/deliveries/").json()
        self.assertEqual((report["sent"], report["failed"], report["retryable"]), (2, 2, 2))
        with patch("resend.Emails.send", return_value={"id": "re-again"}) as sent:
            self.assertEqual(self.post(f"message/{pk}/retry/").json()["done"], "Trying 2 emails again.")
            self.assertEqual(self.post(f"message/{pk}/retry/").json()["done"], "Nothing failed, so nothing was sent again.")
        keys = {call.args[0]["to"][0]: call.args[1]["idempotency_key"] for call in sent.call_args_list}
        self.assertEqual(len(keys), 2)
        refused_row = MailDelivery.objects.get(mail_id=pk, email=refused_address)
        self.assertTrue(next(k for to, k in keys.items() if refused_address in to).endswith(f"{refused_row.key}-1"))
        self.assertTrue(next(k for to, k in keys.items() if unsure.email in to).endswith(f"{unsure.key}-0"))
        self.assertEqual(MailDelivery.objects.filter(mail_id=pk, status=S.SENT).count(), 4)

    def test_the_mail_service_reports_delivery_and_bounces(self):
        pk = self.draft(to=[self.pending], html=f"<p>Dear {chip('first_name')}</p>").json()["id"]
        with patch("resend.Emails.send", side_effect=[{"id": f"re-{n}"} for n in range(4)]):
            self.send(pk)
        D.webhook("email.delivered", "re-0")
        D.webhook("email.bounced", "re-1")
        D.webhook("email.opened", "re-2")
        statuses = sorted(MailDelivery.objects.filter(mail_id=pk).values_list("status", flat=True))
        self.assertEqual(statuses, sorted([S.DELIVERED, S.BOUNCED, S.SENT, S.SENT]))

    def test_a_test_copy_goes_only_to_the_sender(self):
        pk = self.draft(to=[self.pending], html=f"<p>Dear {chip('first_name')}</p>").json()["id"]
        with patch("resend.Emails.send", return_value={"id": "t"}) as sent:
            self.assertEqual(self.post(f"draft/{pk}/test/", {"email": self.members[3].identity.email}).status_code, 200)
        payload = sent.call_args.args[0]
        self.assertEqual(payload["to"], [self.manager.identity.email])
        self.assertTrue(payload["subject"].startswith("[Test]"))
        self.assertIn("Dear Yusuf", payload["html"])
        self.assertFalse(MailDelivery.objects.exists())

    @override_settings(RESEND_API_KEY="", MAIL_QUEUE_INLINE=False)
    def test_without_a_mail_key_nothing_is_sent_and_the_draft_stays(self):
        pk = self.draft(to=["e:hub@example.test"]).json()["id"]
        self.assertEqual(self.send(pk).status_code, 503)
        self.assertEqual(SharedMail.objects.get(pk=pk).folder, "drafts")

    # Replies
    def test_reply_starts_with_the_quote_and_threads_answers_to_private_copies(self):
        reply = self.client.get(API + "start/", {"mode": "replyall", "of": self.letter.pk}).json()
        self.assertEqual(reply["subject"], "Re: Saturday")
        self.assertEqual(reply["compose"]["recipients"]["to"], ["e:hub@example.test"])
        self.assertIn("The room is free.", reply["html"])
        pk = self.draft(to=[self.pending], html=f"<p>Dear {chip('first_name')}</p>").json()["id"]
        with patch("resend.Emails.send", return_value={"id": "re-5"}):
            self.send(pk)
        copy = MailDelivery.objects.filter(mail_id=pk).first()
        answer = {"id": str(uuid4()), "to": [ADDRESS], "from": copy.email, "subject": "Re: Hello", "text": "Done!",
                  "headers": {"In-Reply-To": f"<{copy.key}@diginorth.net>"}}

        class Found:
            def raise_for_status(self):
                pass

            def json(self):
                return answer
        with patch("config.operations.shared_mail.requests.get", return_value=Found()):
            receive({"to": [ADDRESS], "email_id": answer["id"]})
        mail = SharedMail.objects.get(pk=pk)
        self.assertEqual(SharedMail.objects.get(key=answer["id"]).thread, mail.thread or mail.key)

    # Content
    def test_messages_are_cleaned_and_words_come_out_plain(self):
        dirty = '<p onclick="x()">Hi<script>bad()</script> <a href="javascript:alert(1)">link</a><img src="x" onerror="y()"></p>'
        cleaned = clean(dirty)
        for bad in ("onclick", "<script", "javascript:", "onerror"):
            self.assertNotIn(bad, cleaned)
        self.assertIn("Hi", cleaned)
        self.assertEqual(outgoing("<p>Dear\u200b friend</p>"), "<p>Dear friend</p>")
        self.assertEqual(body_text("<div>Hi</div><div>there</div><div><br></div><div>Bye</div>"), "Hi\nthere\n\nBye")
        self.assertEqual(body_text("5 < 6 and <b> is a tag"), "5 < 6 and <b> is a tag")

    def test_document_view_makes_a_pdf_and_can_attach_it(self):
        html = "<h1>Notice</h1><p>Every member should read this.</p><table><tr><td>One</td><td>Two</td></tr></table>"
        download = self.post("pdf/", {"html": html, "options": {"title": "Notice", "orientation": "landscape", "numbers": True}})
        self.assertEqual(download["Content-Type"], "application/pdf")
        self.assertTrue(download.content.startswith(b"%PDF"))
        key = uuid4()
        attached = self.post("pdf/", {"html": html, "attach": True, "mail": str(key), "options": {"title": "Notice"}}).json()
        self.assertEqual((attached["name"], attached["complete"]), ("Notice.pdf", True))
        self.assertEqual(MailFile.objects.get(key=attached["key"]).mail.key, key)

    def test_files_arrive_in_pieces_and_pictures_have_public_links(self):
        picture = BytesIO()
        Image.new("RGB", (4, 4), "blue").save(picture, "PNG")
        data = picture.getvalue()

        def upload(content, **fields):
            part = BytesIO(content)
            part.name = "blob"
            return self.client.post(API + "upload/", {"chunk": part, **fields})
        image = upload(data, size=len(data), index=0, name="dot.png", type="image/png", inline="1").json()
        self.client.logout()
        public = self.client.get(image["url"])
        self.assertEqual((public.status_code, public["Content-Type"], public.content), (200, "image/png", data))
        self.assertEqual(self.client.get(f"/mail/image/{uuid4()}/dot.png").status_code, 404)
        self.client.force_login(self.manager.identity.user)
        self.assertEqual(upload(b"MZ", size=2, index=0, name="run.exe", mail=str(uuid4())).status_code, 400)
        self.assertEqual(upload(b"not a picture", size=13, index=0, name="x.png", type="image/png", inline="1").status_code, 400)
        key, body = uuid4(), b"a" * (512 * 1024) + b"b" * 10
        first = upload(body[:512 * 1024], size=len(body), index=0, name="notes.txt", mail=str(key)).json()
        self.assertFalse(first["complete"])
        self.assertEqual(upload(b"zz", size=len(body), index=1, name="notes.txt", file="nonsense").status_code, 400)
        last = upload(body[512 * 1024:], size=len(body), index=1, name="notes.txt", file=first["key"]).json()
        self.assertTrue(last["complete"])
        self.assertEqual(MailFile.objects.get(key=last["key"]).read(), body)
        self.assertEqual(b"".join(self.client.get(f"{API}file/{last['key']}/").streaming_content), body)

    def test_templates_and_blocks_can_be_saved_shared_and_copied(self):
        gallery = self.client.get(API + "templates/").json()
        self.assertEqual(len(gallery["builtin"]), 10)
        saved = self.post("templates/", {"name": "Weekly", "subject": "This week", "html": "<p>Hi</p>", "shared": True}).json()["template"]
        colleague = workspace("colleague", Role.MANAGEMENT, Scope.ECOSYSTEM)
        self.client.force_login(colleague.identity.user)
        pk = saved["id"].split(":")[1]
        self.assertEqual(self.post(f"templates/{pk}/", {"action": "update", "name": "Mine now"}).status_code, 403)
        copy = self.post(f"templates/{pk}/", {"action": "duplicate"}).json()["template"]
        self.assertEqual((copy["name"], copy["mine"], copy["shared"]), ("Weekly (copy)", True, False))
        self.assertEqual(MailTemplate.objects.count(), 2)
        self.client.force_login(self.manager.identity.user)
        self.post("snippets/", {"kind": "signature", "name": "Office", "html": "<p>DigiNorth Management</p>", "default": True})
        self.assertEqual(MailSnippet.objects.get().default, True)
        self.assertIn("DigiNorth Management", self.client.get(API + "start/").json()["html"])
