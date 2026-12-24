"""Engagement: page visits and active time, reminders, the weekly summary, the away email, setup reminders,
links that count clicks, stopping emails, delivery reports and projects members can ask to join."""
import json
import re
from datetime import timedelta
from unittest import mock

from django.core import signing
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from config.accounts.models import Role, Scope
from config.engage import delivery, jobs
from config.engage.emails import GO_SALT, notice_html
from config.engage.models import Email, JoinRequest, Opening, Switch, Unsubscribe, Visit
from config.operations import models as m, policies as p
from config.people.models import ApplicantIntake, Capability, RegistrationApproval, WorkspaceGrant
from config.test_people import workspace

NOTHING = {"tasks": [], "meetings": [], "replies": {}, "posts": [], "openings": [], "onboarding": None}


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"], PUBLIC_BASE_URL="https://diginorth.test")
class EngageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.member = workspace("engagemember", Role.MEMBER, Scope.ECOSYSTEM)
        cls.other = workspace("engageother", Role.MEMBER, Scope.ECOSYSTEM)
        cls.manager = workspace("engagemanager", Role.MANAGEMENT, Scope.ECOSYSTEM)
        for capability in Capability.values:
            WorkspaceGrant.objects.create(workspace=cls.manager, capability=capability)
        for capability in set(p.GRANTS.values()) - set(Capability.values):
            WorkspaceGrant.objects.create(workspace=cls.manager, capability=capability)
        cls.stage = m.ProjectStage.objects.create(scope=Scope.ECOSYSTEM, name="Prototype", position=100)
        cls.project = m.Project.objects.create(title="SmartAttend", objectives="Attendance by phone for lecture halls.", stage=cls.stage,
                                               lead=cls.other, created_by=cls.manager, scope=Scope.ECOSYSTEM)
        now = timezone.now()
        cls.task = m.Task.objects.create(scope=Scope.ECOSYSTEM, created_by=cls.manager, title="Map the problem", description="Interview three students.",
                                         assignee=cls.member, due=now + timedelta(hours=30), status=m.Task.Status.ASSIGNED)
        cls.meeting = m.Meeting.objects.create(scope=Scope.ECOSYSTEM, created_by=cls.manager, title="Homebrew gathering", purpose="Meet the cohort",
                                               starts=now + timedelta(hours=20), ends=now + timedelta(hours=22), location="AFIT hall",
                                               status=m.Meeting.Status.SCHEDULED, audience=m.Meeting.Audience.INVITED)
        m.Registration.objects.create(meeting=cls.meeting, participant=cls.member, expected=True)

    def use(self, who):
        self.client.force_login(who.identity.user)

    # ---- Visits ------------------------------------------------------------------------------------------------------

    def test_visits_are_recorded_for_the_person_and_time_never_runs_ahead(self):
        self.use(self.member)
        page = self.client.get(reverse("dashboard"))
        self.assertContains(page, 'data-visit="/dashboard/engage/visit/"')
        created = self.client.post(reverse("engage-visit"), json.dumps({"path": "/work/", "page": "work", "title": "My tasks"}),
                                   content_type="application/json")
        visit = Visit.objects.get(pk=created.json()["id"])
        self.assertEqual((visit.workspace, visit.page), (self.member, "work"))
        # Claiming an hour on a page opened a moment ago only counts the seconds since it opened.
        self.client.post(reverse("engage-visit-time", args=[visit.pk]), {"seconds": "3600"})
        visit.refresh_from_db()
        self.assertLess(visit.seconds, 30)
        Visit.objects.filter(pk=visit.pk).update(started=timezone.now() - timedelta(minutes=10))
        self.client.post(reverse("engage-visit-time", args=[visit.pk]), {"seconds": "120"})
        self.client.post(reverse("engage-visit-time", args=[visit.pk]), {"seconds": "60"})
        visit.refresh_from_db()
        self.assertEqual(visit.seconds, 120)
        # Nobody else can change it, and only pages on this site are recorded.
        self.use(self.other)
        self.assertEqual(self.client.post(reverse("engage-visit-time", args=[visit.pk]), {"seconds": "500"}).status_code, 404)
        self.assertEqual(self.client.post(reverse("engage-visit"), json.dumps({"path": "https://elsewhere.test/"}),
                                          content_type="application/json").status_code, 400)

    # ---- Reminders ---------------------------------------------------------------------------------------------------

    def test_nothing_is_written_until_management_turns_it_on_and_then_only_once(self):
        jobs.tick(write=lambda *_: None)
        self.assertFalse(m.Notice.objects.filter(event_key__startswith="reminder:").exists())
        self.assertFalse(Email.objects.exists())
        Switch.objects.create(key="reminders", on=True)
        jobs.tick(write=lambda *_: None)
        jobs.tick(write=lambda *_: None)
        notices = m.Notice.objects.filter(workspace=self.member, event_key__startswith="reminder:")
        self.assertEqual(sorted(n.kind for n in notices), ["meeting", "task"])
        task_notice = notices.get(kind="task")
        self.assertIn("Map the problem", task_notice.title)
        self.assertEqual(task_notice.link, reverse("operations:detail", args=["task", self.task.pk]))
        self.assertTrue(notices.get(kind="meeting").title.startswith("Tomorrow: "))
        # Each reminder also waits to be emailed, in the DigiNorth look with a button.
        self.assertEqual(m.NotificationEmail.objects.filter(notice__in=notices).count(), 2)
        html = notice_html(task_notice.title, task_notice.body, "https://diginorth.test/work/")
        self.assertIn("diginorth-email-logo", html)
        self.assertIn("Open in DigiNorth", html)

    def test_a_declined_meeting_gets_no_reminder(self):
        m.Registration.objects.filter(meeting=self.meeting, participant=self.member).update(response=m.Registration.Response.DECLINED)
        jobs.remind()
        self.assertFalse(m.Notice.objects.filter(kind="meeting", event_key__startswith="reminder:").exists())

    # ---- Weekly summary and away email -------------------------------------------------------------------------------

    def test_weekly_summary_lists_what_is_waiting_once_a_week(self):
        Opening.objects.create(project=self.project, opened_by=self.manager, looking_for="Someone who can test with students")
        # The other member leads the only open project and has no work: they are not asked to join their own project,
        # only to post an update on it, after their onboarding step.
        self.assertEqual(jobs.weekly(force=True), 2)
        lead_email = Email.objects.get(workspace=self.other).html
        self.assertNotIn("Projects looking for people", lead_email)
        self.assertIn("Post this week&#x27;s update on SmartAttend", lead_email)
        email = Email.objects.get(workspace=self.member)
        self.assertIn("1 task", email.subject)
        for words in ("Map the problem", "SmartAttend", "Someone who can test with students", "/go/", "/go/stop/", "Hello Engagemember"):
            self.assertIn(words, email.html)
        self.assertIn("Map the problem", email.text)
        self.assertEqual(jobs.weekly(force=True), 0)

    def test_people_with_nothing_waiting_get_no_email(self):
        with mock.patch("config.engage.emails.waiting_for", return_value=NOTHING):
            self.assertEqual(jobs.weekly(force=True), 0)
            self.assertEqual(jobs.away(force=True), 0)
        self.assertFalse(Email.objects.exists())

    def test_away_email_once_per_absence_and_never_right_after_another(self):
        user = self.member.identity.user
        user.last_login = timezone.now() - timedelta(days=10)
        user.save(update_fields=["last_login"])
        self.assertEqual(jobs.away(force=True), 1)
        email = Email.objects.get(workspace=self.member)
        self.assertEqual(email.kind, "quiet")
        self.assertIn("since your last visit", email.html)
        Email.objects.filter(pk=email.pk).update(created=timezone.now() - timedelta(days=5))
        self.assertEqual(jobs.away(force=True), 0)  # Same absence.
        # A weekly summary two days ago holds back the away email for a new absence too.
        Email.objects.all().delete()
        Email.objects.create(kind="weekly", key="weekly:x", workspace=self.member, address="a@b.test", subject="s", html="h", text="t")
        self.assertEqual(jobs.away(force=True), 0)

    def test_the_stop_link_works_without_signing_in_and_can_be_undone(self):
        Opening.objects.create(project=self.project, opened_by=self.manager)
        jobs.weekly(force=True)
        stop = re.search(r'href="https://diginorth.test(/go/stop/[^"]+)"', Email.objects.get(workspace=self.member).html).group(1)
        self.assertContains(self.client.get(stop), "Stop the")
        self.client.post(stop)
        self.assertTrue(Unsubscribe.objects.filter(workspace=self.member, kind="weekly").exists())
        Email.objects.all().delete()
        jobs.weekly(force=True)
        self.assertFalse(Email.objects.filter(workspace=self.member).exists())
        self.client.post(stop, {"again": "1"})
        self.assertFalse(Unsubscribe.objects.exists())

    # ---- Links and delivery ------------------------------------------------------------------------------------------

    def test_buttons_count_the_click_then_open_only_pages_on_this_site(self):
        email = Email.objects.create(kind="weekly", key="weekly:y", workspace=self.member, address="a@b.test", subject="s", html="h", text="t")
        token = signing.dumps([email.pk, "/work/"], salt=GO_SALT, compress=True)
        response = self.client.get(reverse("engage-go", args=[token]))
        self.assertRedirects(response, "/work/", fetch_redirect_response=False)
        email.refresh_from_db()
        self.assertIsNotNone(email.clicked)
        self.use(self.member)
        session = self.client.session
        session["engage_source"] = "weekly"
        session.save()
        visit = self.client.post(reverse("engage-visit"), json.dumps({"path": "/work/"}), content_type="application/json").json()["id"]
        self.assertEqual(Visit.objects.get(pk=visit).source, "weekly")
        outside = signing.dumps([email.pk, "//elsewhere.test/"], salt=GO_SALT, compress=True)
        self.assertRedirects(self.client.get(reverse("engage-go", args=[outside])), reverse("dashboard"), fetch_redirect_response=False)
        self.assertRedirects(self.client.get(reverse("engage-go", args=["made-up"])), reverse("dashboard"), fetch_redirect_response=False)

    @override_settings(RESEND_API_KEY="test-key", RESEND_FROM_EMAIL="DigiNorth <admin@diginorth.test>")
    def test_each_email_is_sent_once_and_delivery_reports_are_kept(self):
        email = Email.objects.create(kind="weekly", key="weekly:z", workspace=self.member, address=self.member.identity.email,
                                     subject="s", html="h", text="t")
        with mock.patch("config.engage.delivery.transmit", return_value={"id": "re_1"}) as sent, mock.patch("time.sleep"):
            self.assertEqual(delivery.send_pending(), 1)
            self.assertEqual(delivery.send_pending(), 0)
        self.assertEqual(sent.call_count, 1)
        email.refresh_from_db()
        self.assertEqual((email.status, email.provider_id), ("accepted", "re_1"))
        delivery.webhook("email.delivered", "re_1")
        delivery.webhook("email.delivered", "re_1")
        email.refresh_from_db()
        self.assertEqual(email.status, "delivered")
        delivery.webhook("email.bounced", "re_1")
        self.assertTrue(delivery.unreachable(self.member.identity.email))
        # A bounced address is written down but never sent to again.
        Email.objects.filter(pk=email.pk).update(created=timezone.now() - timedelta(days=5))
        Opening.objects.create(project=self.project, opened_by=self.manager)
        jobs.weekly(force=True)
        self.assertEqual(Email.objects.get(key__startswith="weekly:" + str(self.member.pk)).status, "skipped")

    # ---- People approved without an account --------------------------------------------------------------------------

    def test_setup_reminders_carry_a_fresh_link_and_skip_bounced_addresses(self):
        old = timezone.now() - timedelta(days=10)
        waiting = ApplicantIntake.objects.create(email="waiting@example.test", name="Nafisa Sada", requested=old, provider_id="re_old")
        RegistrationApproval.objects.create(intake=waiting, actor=self.manager, delivery="delivered")
        bounced = ApplicantIntake.objects.create(email="gone@example.test", name="Joshua Sati", requested=old, provider_id="re_old2")
        RegistrationApproval.objects.create(intake=bounced, actor=self.manager, delivery="bounced")
        self.use(self.member)
        self.assertEqual(self.client.post(reverse("engage-remind-setup")).status_code, 403)
        self.use(self.manager)
        page = self.client.get(reverse("engagement"))
        self.assertContains(page, "Send a reminder to 1 person")
        self.assertContains(self.client.get(reverse("engage-preview", args=["setup"]), {"intake": waiting.pk}), "Your DigiNorth account is waiting")
        self.client.post(reverse("engage-remind-setup"))
        email = Email.objects.get(kind="setup")
        self.assertEqual((email.intake, email.queued_by, email.status), (waiting, self.manager, "pending"))
        self.assertIn("Hello Nafisa", email.html)
        waiting.refresh_from_db()
        self.assertEqual((waiting.invite_version, waiting.provider_id), (2, "re_old"))
        # The button opens the account page through /go/, and the link inside works for another seven days.
        go = re.search(r'href="https://diginorth.test(/go/[^"]+)"', email.html).group(1)
        self.client.logout()
        target = self.client.get(go)["Location"]
        self.assertTrue(target.startswith("/join/account/"))
        self.assertContains(self.client.get(target), "Create your DigiNorth account")
        self.use(self.manager)
        self.client.post(reverse("engage-remind-setup"))
        self.assertEqual(Email.objects.filter(kind="setup").count(), 1)
        self.assertFalse(Email.objects.filter(intake=bounced).exists())

    # ---- The Engagement page -----------------------------------------------------------------------------------------

    def test_engagement_page_is_for_ecosystem_management_and_switches_are_recorded(self):
        Visit.objects.create(workspace=self.member, path="/work/", page="work", seconds=300)
        self.use(self.member)
        self.assertEqual(self.client.get(reverse("engagement")).status_code, 403)
        self.use(self.manager)
        page = self.client.get(reverse("engagement"))
        for words in ("Members who visited", "1 of 2", "Emails that bring people back", "Weekly summary", "Where members spend their time"):
            self.assertContains(page, words)
        self.client.post(reverse("engage-switch", args=["weekly"]), {"on": "1"})
        self.assertTrue(Switch.objects.get(key="weekly", on=True).changed_by == self.manager)
        self.assertContains(self.client.get(reverse("engage-preview", args=["weekly"]), {"member": self.member.pk}), "Subject: Your week at DigiNorth")
        self.assertContains(self.client.get(reverse("operations:index", args=["insights"])), reverse("engagement"))

    # ---- Projects to join --------------------------------------------------------------------------------------------

    def test_members_ask_to_join_and_the_lead_answers(self):
        self.use(self.member)
        self.assertContains(self.client.get(reverse("open-projects")), "No project is looking for people right now")
        self.use(self.other)  # The lead opens their own project.
        self.client.post(reverse("open-projects"), {"op": "open", "project": self.project.pk, "looking_for": "A tester"})
        self.assertTrue(Opening.objects.filter(project=self.project, closed=None).exists())
        self.use(self.member)
        home = self.client.get(reverse("dashboard"))
        self.assertContains(home, "Projects for you")
        self.assertEqual([card["project"] for card in home.context["home"]["projects"]], [self.project])
        page_url = reverse("project-page", args=[self.project.pk])
        self.assertContains(self.client.get(page_url), "Ask to join")
        self.client.post(reverse("open-projects"), {"op": "ask", "project": self.project.pk, "message": "I can test with my class."})
        request = JoinRequest.objects.get(member=self.member)
        self.assertTrue(m.Notice.objects.filter(workspace=self.other, event_key=f"join-request:{request.pk}").exists())
        self.assertContains(self.client.get(page_url), "Request pending")
        # Asking again changes nothing, and the person asking cannot answer.
        self.client.post(reverse("open-projects"), {"op": "ask", "project": self.project.pk})
        self.assertEqual(JoinRequest.objects.count(), 1)
        self.assertEqual(self.client.post(reverse("open-projects"), {"op": "accept", "request": request.pk}).status_code, 403)
        self.assertFalse(p.records(self.member, "project").filter(pk=self.project.pk).exists())
        self.use(self.other)
        self.assertContains(self.client.get(page_url), "I can test with my class.")
        self.client.post(reverse("open-projects"), {"op": "accept", "request": request.pk})
        self.assertTrue(m.ProjectMember.objects.filter(project=self.project, participant=self.member, ended=None).exists())
        self.assertTrue(p.records(self.member, "project").filter(pk=self.project.pk).exists())
        self.assertTrue(m.Notice.objects.filter(workspace=self.member, title__startswith="You're on the SmartAttend team").exists())

    def test_only_the_lead_or_management_can_open_a_project(self):
        self.use(self.member)
        self.assertEqual(self.client.post(reverse("open-projects"), {"op": "open", "project": self.project.pk}).status_code, 404)
        self.use(self.manager)
        self.client.post(reverse("open-projects"), {"op": "open", "project": self.project.pk})
        self.client.post(reverse("open-projects"), {"op": "close", "project": self.project.pk})
        self.assertIsNotNone(Opening.objects.get(project=self.project).closed)


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"], PUBLIC_BASE_URL="https://diginorth.test",
                   RESEND_API_KEY="test-key", RESEND_FROM_EMAIL="DigiNorth <admin@diginorth.test>", RESEND_DOMAIN="diginorth.test")
class SentFolderTests(TestCase):
    """Every email DigiNorth sends by itself is filed in Sent, once, without the private links."""
    @classmethod
    def setUpTestData(cls):
        cls.member = workspace("sentmember", Role.MEMBER, Scope.ECOSYSTEM)
        cls.manager = workspace("sentmanager", Role.MANAGEMENT, Scope.ECOSYSTEM)
        for capability in Capability.values:
            WorkspaceGrant.objects.create(workspace=cls.manager, capability=capability)

    def test_engagement_emails_are_filed_once_without_private_links(self):
        from config.engage.emails import setup_email
        from config.operations.models import MailDelivery, SharedMail
        intake = ApplicantIntake.objects.create(email="new@example.test", name="Nafisa Sada", provider_id="re_x")
        RegistrationApproval.objects.create(intake=intake, actor=self.manager, delivery="delivered")
        jobs.setup_reminders(self.manager)
        email = Email.objects.get(kind="setup")
        self.assertIn("/go/", email.html)
        with mock.patch("config.engage.delivery.transmit", return_value={"id": "re_setup"}), mock.patch("time.sleep"):
            delivery.send_pending()
            delivery.send_pending()
        mail = SharedMail.objects.get(folder="sent")
        self.assertEqual((mail.address, mail.recipients, mail.author, mail.unread), ("new@example.test", ["new@example.test"], self.manager.identity, False))
        for private in ("/go/", "/join/account/", "<title>", "<body"):
            self.assertNotIn(private, mail.html)
        self.assertIn("Set up my account", mail.html)
        self.assertIn("https://diginorth.test/join/", mail.html)
        self.assertEqual(MailDelivery.objects.get(mail=mail).status, "sent")
        # The mail service's report reaches the copy too.
        from config.operations.mail_delivery import webhook
        webhook("email.delivered", "re_setup")
        self.assertEqual(MailDelivery.objects.get(mail=mail).status, "delivered")
        # Sent shows it as one of ours, with the design.
        self.client.force_login(self.manager.identity.user)
        listing = self.client.get("/dashboard/mail/api/list/", {"folder": "sent"})
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.json()["rows"][0]["who"][:3], "To ")
        design = self.client.get(f"/dashboard/mail/api/message/{mail.pk}/html/")
        self.assertEqual(design.status_code, 200)
        self.assertIn("Set up my account", design.json()["html"])
        self.assertIn("<table", design.json()["html"])

    def test_platform_and_notification_emails_are_filed_and_the_fill_command_adds_nothing_twice(self):
        from django.core.management import call_command
        from config.operations.models import SharedMail
        from config.people.invitations import deliver_email
        with mock.patch("resend.Emails.send", return_value={"id": "re_invite"}):
            deliver_email("someone@example.test", "Your DigiNorth application dashboard",
                          '<p><a href="https://diginorth.test/join/account/abc123:xyz/">Create your account</a></p>', "Create: https://diginorth.test/join/account/abc123:xyz/",
                          idempotency_key="applicant-1-1")
        filed = SharedMail.objects.get(folder="sent", address="someone@example.test")
        self.assertNotIn("abc123", filed.html + filed.body)
        from config.operations import services as s
        s.inform(self.member, "task", m.Task.objects.create(scope=Scope.ECOSYSTEM, created_by=self.manager, title="Map it", description="d",
                                                             assignee=self.member, status="assigned").pk, "task:x:assigned", "New task assignment")
        with mock.patch("resend.Emails.send", return_value={"id": "re_notice"}), mock.patch("time.sleep"):
            call_command("process_notification_emails", stdout=__import__("io").StringIO())
        notice = SharedMail.objects.get(folder="sent", address=self.member.identity.email)
        self.assertIn("Open in DigiNorth", notice.html)
        before = SharedMail.objects.count()
        call_command("engage_fill_sent", stdout=__import__("io").StringIO())
        call_command("engage_fill_sent", stdout=__import__("io").StringIO())
        self.assertEqual(SharedMail.objects.count(), before)
        # An email sent before copies were kept is filed by the command, once; a dry run keeps nothing.
        from config.engage.models import Email
        Email.objects.create(kind="weekly", key="weekly:old", workspace=self.member, address=self.member.identity.email,
                             subject="Your week at DigiNorth", html="<html><body><p>Old week</p></body></html>", text="Old week",
                             status="sent", provider_id="re_old", sent=timezone.now())
        out = __import__("io").StringIO()
        call_command("engage_fill_sent", "--dry-run", stdout=out)
        self.assertIn("Filed 1 engagement email in Sent.", out.getvalue())
        self.assertEqual(SharedMail.objects.count(), before)
        call_command("engage_fill_sent", stdout=__import__("io").StringIO())
        call_command("engage_fill_sent", stdout=__import__("io").StringIO())
        self.assertEqual(SharedMail.objects.count(), before + 1)
        self.assertEqual(SharedMail.objects.get(subject="Your week at DigiNorth").html, "<p>Old week</p>")
