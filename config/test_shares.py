"""Shared links (diginorth.net/j/<slug>/): what opening one records, how a person becomes known (only by signing in or
registering from that browser), what is left out (link previews, the team, test accounts) and the staff pages.
Nothing here may send an email or stop anyone from signing in or registering."""
from datetime import timedelta
from unittest.mock import patch

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from config.accounts.models import Role, Scope
from config.engage import shares
from config.engage.models import ShareLink, ShareVisit, Visit
from config.people import models as pm
from config.test_people import workspace

PERSONAL = {"full_name": "Ada Musa", "email": "ada.share@example.test", "phone": "+234 800 1234567", "institution": "KASU",
            "field": "Engineering", "current_status": "Undergraduate", "consent": "on"}
PHONE = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/131.0 Mobile Safari/537.36"


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class SharedLinkTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.member = workspace("sharemember", Role.MEMBER, Scope.ECOSYSTEM)
        pm.Membership.objects.update_or_create(identity=cls.member.identity, scope=Scope.ECOSYSTEM,
                                               defaults={"status": "active", "activated_at": timezone.now()})
        cls.manager = workspace("sharemanager", Role.MANAGEMENT, Scope.ECOSYSTEM)
        cls.link = ShareLink.objects.create(slug="whatsapp", label="WhatsApp group", created_by=cls.manager)

    def open(self, slug="whatsapp", agent=PHONE, method="get"):
        return getattr(self.client, method)(f"/j/{slug}/", HTTP_USER_AGENT=agent)

    def sign_in(self, who):
        self.client.force_login(who.identity.user)
        session = self.client.session
        session["active_workspace_id"] = who.pk
        session.save()

    # ---- opening the link ----------------------------------------------------------------------------------------------

    def test_opening_shows_both_ways_in_and_counts_the_browser_once(self):
        page = self.open()
        self.assertContains(page, "I'm new: apply to join")
        self.assertContains(page, "I already have an account: sign in")
        self.assertContains(page, 'property="og:title" content="Join DigiNorth"')
        self.assertIn(shares.COOKIE, page.cookies)
        self.assertTrue(page.cookies[shares.COOKIE]["httponly"])
        self.open()
        visit = ShareVisit.objects.get()
        self.assertEqual((visit.opens, visit.workspace_id, visit.intake_id, visit.staff), (2, None, None, False))
        self.assertEqual(len(mail.outbox), 0)

    def test_previews_and_head_requests_are_not_counted(self):
        for agent in ("WhatsApp/2.24.25.78 A", "facebookexternalhit/1.1", "TelegramBot (like TwitterBot)"):
            self.assertEqual(self.open(agent=agent).status_code, 200)
        self.open(method="head")
        self.assertFalse(ShareVisit.objects.exists())

    def test_unknown_link_is_not_found_and_a_closed_link_still_opens_without_counting(self):
        self.assertEqual(self.open("nothing-here").status_code, 404)
        ShareLink.objects.filter(pk=self.link.pk).update(closed=timezone.now())
        self.assertContains(self.open(), "I'm new: apply to join")
        self.assertFalse(ShareVisit.objects.exists())

    def test_a_tampered_cookie_is_replaced(self):
        self.client.cookies[shares.COOKIE] = "x" * 40 + "<script>"
        page = self.open()
        self.assertRegex(page.cookies[shares.COOKIE].value, r"^[A-Za-z0-9_-]{16,32}$")
        self.assertEqual(ShareVisit.objects.get().browser, page.cookies[shares.COOKIE].value)

    # ---- who it was ----------------------------------------------------------------------------------------------------

    def test_a_signed_in_member_goes_to_home_and_is_known(self):
        self.sign_in(self.member)
        page = self.open()
        self.assertRedirects(page, reverse("dashboard"), fetch_redirect_response=False)
        self.assertEqual(ShareVisit.objects.get().workspace, self.member)

    def test_signing_in_after_opening_the_link_makes_the_member_known(self):
        self.open()
        response = self.client.post(reverse("login"), {"email": self.member.identity.email, "password": "unused-test-password"})
        self.assertEqual(response.status_code, 302)
        visit = ShareVisit.objects.get()
        self.assertEqual(visit.workspace, self.member)
        self.assertIsNotNone(visit.signed_in)

    def test_an_old_visit_does_not_claim_a_later_sign_in(self):
        self.open()
        ShareVisit.objects.update(last_seen=timezone.now() - timedelta(days=shares.ATTACH_DAYS + 1))
        self.sign_in(self.member)
        self.assertIsNone(ShareVisit.objects.get().workspace_id)

    def test_registering_after_opening_the_link_is_noted(self):
        self.open()
        with patch("config.people.intake.deliver_email", return_value={"id": "provider-id"}), self.captureOnCommitCallbacks(execute=True):
            response = self.client.post("/join/", PERSONAL)
        self.assertRedirects(response, reverse("intake-sent"), fetch_redirect_response=False)
        visit = ShareVisit.objects.get()
        self.assertEqual(visit.intake, pm.ApplicantIntake.objects.get(email=PERSONAL["email"]))
        self.assertIsNotNone(visit.registered)

    def test_registering_still_works_if_noting_it_fails(self):
        self.open()
        with patch.object(shares, "current_visit", side_effect=RuntimeError("database away")), \
             patch("config.people.intake.deliver_email", return_value={"id": "provider-id"}), self.captureOnCommitCallbacks(execute=True):
            response = self.client.post("/join/", PERSONAL)
        self.assertRedirects(response, reverse("intake-sent"), fetch_redirect_response=False)
        self.assertTrue(pm.ApplicantIntake.objects.filter(email=PERSONAL["email"]).exists())

    def test_signing_in_still_works_if_noting_it_fails(self):
        self.open()
        with patch.object(shares, "current_visit", side_effect=RuntimeError("database away")):
            response = self.client.post(reverse("login"), {"email": self.member.identity.email, "password": "unused-test-password"})
        self.assertEqual(response.status_code, 302)

    def test_the_team_is_left_out_of_the_figures(self):
        self.sign_in(self.manager)
        self.open()
        visit = ShareVisit.objects.get()
        self.assertTrue(visit.staff)
        figures = shares.summary(self.link)
        self.assertEqual((figures["visitors"], figures["staff"]), (0, 1))

    # ---- figures and staff pages ---------------------------------------------------------------------------------------

    def test_figures_sort_people_into_what_they_did(self):
        now = timezone.now()
        Visit.objects.create(workspace=self.member, page="home", seconds=150, started=now)
        ShareVisit.objects.create(link=self.link, browser="a" * 22, workspace=self.member, signed_in=now, first_seen=now - timedelta(minutes=5))
        intake = pm.ApplicantIntake.objects.create(email="new@example.test", name="New Person")
        ShareVisit.objects.create(link=self.link, browser="b" * 22, intake=intake, registered=now, opens=3)
        ShareVisit.objects.create(link=self.link, browser="c" * 22)
        rows = shares.people_of(self.link)
        figures = shares.summary(self.link, rows)
        self.assertEqual((figures["visitors"], figures["opens"], figures["members"], figures["new"], figures["unknown"]), (3, 5, 1, 1, 1))
        member_row = next(r for r in rows if r["kind"] == "member")
        self.assertEqual((member_row["visits"], member_row["minutes"]), (1, 2))
        self.assertEqual(next(r for r in rows if r["kind"] == "new")["step"], "Started registering")

    def test_management_makes_a_link_and_reads_its_report_members_cannot(self):
        self.sign_in(self.member)
        self.assertEqual(self.client.get(reverse("share-links")).status_code, 403)
        self.sign_in(self.manager)
        self.assertContains(self.client.get(reverse("engagement")), "Shared links")
        response = self.client.post(reverse("share-links"), {"label": "Instagram bio", "slug": "Insta"})
        link = ShareLink.objects.get(slug="insta")
        self.assertRedirects(response, reverse("share-link-report", args=[link.pk]), fetch_redirect_response=False)
        self.assertContains(self.client.post(reverse("share-links"), {"label": "Again", "slug": "insta"}), "already exists")
        page = self.client.get(reverse("share-link-report", args=[link.pk]))
        self.assertContains(page, "/j/insta/")
        self.assertContains(page, "Nobody has signed in or registered from this link yet.")
        self.client.post(reverse("share-link-report", args=[link.pk]), {"op": "close"})
        link.refresh_from_db()
        self.assertIsNotNone(link.closed)
        self.assertContains(self.client.get(reverse("share-links")), "Not counting")
