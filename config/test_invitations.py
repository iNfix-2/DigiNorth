from datetime import timedelta
import re
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured
from django.db import IntegrityError
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from config.accounts.models import EmailIdentity, Role, RoleAssignment, Scope
from config.invitation_url import public_origin
from config.people import models as m
from config.people.invitations import new_token, prepare_appointment_send, token_matches
from config.operations.models import Notice


@override_settings(PUBLIC_BASE_URL="https://members.example.test")
class InvitationFlowTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user("manager", password="not-used")
        self.identity = EmailIdentity.objects.create(user=user, email="manager@example.test")
        self.manager = RoleAssignment.objects.create(identity=self.identity, role=Role.MANAGEMENT,
            scope=Scope.ECOSYSTEM, active=True, is_default=True)
        m.WorkspaceGrant.objects.create(workspace=self.manager, capability=m.Capability.INVITE)
        self.client.force_login(user)

    def draft_data(self, **extra):
        return {"token": str(uuid4()), "first_name": "Ada", "last_name": "Lovelace",
                "email": "ada@example.test", "phone": "08012345678", "message": "Welcome!", **extra}

    def test_draft_is_saved_without_calling_resend(self):
        with patch("resend.Emails.send") as send:
            response = self.client.post(reverse("invitations:new"), {**self.draft_data(), "submit_action": "draft"})
        self.assertEqual(response.status_code, 302)
        invitation = m.Invitation.objects.get(email="ada@example.test")
        self.assertEqual(invitation.status, m.Invitation.Status.DRAFT)
        self.assertEqual(invitation.email_status, m.Invitation.EmailStatus.NOT_SENT)
        send.assert_not_called()

    def test_preview_can_go_back_without_losing_anything(self):
        data = self.draft_data(message="We loved your robot arm.\nCome and build with us.")
        preview = self.client.post(reverse("invitations:new"), {**data, "submit_action": "preview"})
        self.assertTemplateUsed(preview, "people/invitation_preview.html")
        self.assertContains(preview, "Come and build with us.")
        again = self.client.post(reverse("invitations:new"), {**data, "submit_action": "edit"})
        self.assertTemplateUsed(again, "people/invitation_form.html")
        self.assertContains(again, "We loved your robot arm.")
        self.assertContains(again, 'value="Lovelace"')
        self.assertFalse(m.Invitation.objects.exists())

    @override_settings(RESEND_API_KEY="re_test", RESEND_DOMAIN="example.test",
                       RESEND_FROM_EMAIL="invites@example.test", RESEND_REPLY_TO="reply@example.test")
    def test_send_uses_resend_sdk_and_persists_provider_reference(self):
        with patch("resend.Emails.send", return_value=SimpleNamespace(id="email-ref-123")) as send:
            response = self.client.post(reverse("invitations:new"), {**self.draft_data(), "submit_action": "send"})
        self.assertEqual(response.status_code, 302)
        invitation = m.Invitation.objects.get(email="ada@example.test")
        self.assertEqual(invitation.email_status, m.Invitation.EmailStatus.SENT)
        self.assertEqual(invitation.provider_email_id, "email-ref-123")
        self.assertEqual(invitation.delivery_attempts, 1)
        args, options = send.call_args.args
        self.assertEqual(args["from"], "DigiNorth Management <invites@example.test>")
        self.assertEqual(args["to"], ["ada@example.test"])
        self.assertEqual(args["reply_to"], "reply@example.test")
        self.assertNotIn("cc", args)
        self.assertNotIn("bcc", args)
        self.assertIn("html", args)
        self.assertIn("text", args)
        self.assertIn('src="https://members.example.test/static/images/diginorth-logo.png"', args["html"])
        self.assertIn("idempotency_key", options)
        self.assertEqual(invitation.email_provider, "resend")

    @override_settings(RESEND_API_KEY="re_test", RESEND_DOMAIN="example.test",
                       RESEND_FROM_EMAIL="invites@example.test")
    def test_provider_error_is_sanitised_and_does_not_expose_credentials(self):
        with patch("resend.Emails.send", side_effect=RuntimeError("authorization failed re_supersecret")):
            response = self.client.post(reverse("invitations:new"), {**self.draft_data(), "submit_action": "send"})
        self.assertEqual(response.status_code, 302)
        invitation = m.Invitation.objects.get(email="ada@example.test")
        self.assertEqual(invitation.email_status, m.Invitation.EmailStatus.FAILED)
        self.assertNotIn("re_supersecret", invitation.delivery_error)

    @override_settings(RESEND_API_KEY="re_test", RESEND_DOMAIN="example.test",
                       RESEND_FROM_EMAIL="invites@example.test")
    def test_provider_response_without_message_id_is_uncertain(self):
        with patch("resend.Emails.send", return_value=SimpleNamespace()):
            response = self.client.post(reverse("invitations:new"), {**self.draft_data(), "submit_action": "send"})
        self.assertEqual(response.status_code, 302)
        invitation = m.Invitation.objects.get(email="ada@example.test")
        self.assertEqual(invitation.email_status, m.Invitation.EmailStatus.UNCERTAIN)
        self.assertEqual(invitation.provider_email_id, "")
        self.assertIn("no provider message ID", invitation.delivery_error)

    def test_activation_consumes_single_use_token_and_assigns_member_scope(self):
        token, token_hash = new_token()
        invite = m.Invitation.objects.create(first_name="Ada", last_name="Lovelace", email="ada@example.test",
            scope=Scope.ECOSYSTEM, invited_by=self.manager, status=m.Invitation.Status.OUTSTANDING,
            email_status=m.Invitation.EmailStatus.SENT, token_hash=token_hash,
            expires_at=timezone.now() + timedelta(hours=72))
        url = reverse("invitations:accept", args=[token])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertTrue(token_matches(invite, token))
        response = self.client.post(url, {"password1": "Member-long-unique-2841", "password2": "Member-long-unique-2841"})
        self.assertRedirects(response, reverse("login"), fetch_redirect_response=False)
        invite.refresh_from_db()
        self.assertEqual(invite.status, m.Invitation.Status.ACCEPTED)
        self.assertTrue(invite.token_hash)
        assignment = RoleAssignment.objects.get(identity=invite.account)
        self.assertEqual((assignment.role, assignment.scope), (Role.MEMBER, Scope.ECOSYSTEM))
        user = invite.account.user
        self.assertTrue(user.check_password("Member-long-unique-2841"))
        self.assertEqual(m.Membership.objects.filter(identity=invite.account).count(), 1)
        self.assertTrue(token_matches(invite, token))
        accepted = self.client.get(url)
        self.assertContains(accepted, "Invitation already accepted", status_code=400)
        self.assertTrue(Notice.objects.filter(workspace=self.manager, event_key=f"invitation:{invite.pk}:accepted").exists())

    @override_settings(DEBUG=True, PUBLIC_BASE_URL="http://127.0.0.1:8000", RESEND_API_KEY="re_test",
                       RESEND_DOMAIN="example.test", RESEND_FROM_EMAIL="invites@example.test")
    def test_anonymous_csrf_protected_activation_from_mocked_email_through_member_login(self):
        with patch("resend.Emails.send", return_value=SimpleNamespace(id="synthetic-email-id")) as send:
            sent = self.client.post(reverse("invitations:new"),
                {**self.draft_data(), "submit_action": "send"})
        self.assertEqual(sent.status_code, 302)
        email = send.call_args.args[0]
        self.assertEqual(email["subject"], "You're Invited to Join the DigiNorth Ecosystem")
        html_email = email["html"]
        match = re.search(r'href="(http://127\.0\.0\.1:8000/invitations/accept/[^\"]+)"', html_email)
        self.assertIsNotNone(match)
        public_link = match.group(1)
        self.assertTrue(public_link.startswith("http://127.0.0.1:8000/invitations/accept/"))
        self.assertIn(public_link, email["text"].splitlines())
        self.assertIn(f">{public_link}</p>", html_email)
        self.assertIn("Welcome!", email["text"])
        self.assertNotIn("{{ accept_url }}", html_email + email["text"])
        path = urlsplit(public_link).path
        self.assertRegex(path, r"^/invitations/accept/[A-Za-z0-9_-]{43}/$")
        self.assertEqual(self.client.get("/dashboard/").context["metrics"][0][1], 0)

        # A new, CSRF-enforcing client models an incognito recipient with no session.
        recipient = Client(enforce_csrf_checks=True)
        page = recipient.get(path, HTTP_HOST="127.0.0.1")
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.headers["Referrer-Policy"], "strict-origin")
        with self.assertLogs("django.security.csrf", level="WARNING") as logs:
            blocked = recipient.post(path, HTTP_HOST="127.0.0.1", HTTP_ORIGIN="null")
        self.assertEqual(blocked.status_code, 403)
        self.assertNotIn(path, logs.output[0])
        self.assertEqual(recipient.get(urlsplit(next(line for line in email["text"].splitlines()
                                                   if line == public_link)).path, HTTP_HOST="127.0.0.1").status_code, 200)
        self.assertEqual(m.Invitation.objects.get(email="ada@example.test").status, m.Invitation.Status.OUTSTANDING)
        body = page.content.decode()
        for expected in ("Activate your account", "Welcome to DigiNorth, Ada Lovelace", "Invited email address", "Create password",
                         "Confirm password", "Activate Account", "/static/css/auth.css?v=signin-card-20261223",
                         "/static/js/auth.js?v=activation-20261203", "/static/images/diginorth-logo.png"):
            self.assertIn(expected, body)
        self.assertFalse(page.context["form"].fields["password1"].disabled)
        self.assertFalse(page.context["form"].fields["password2"].disabled)
        csrf = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', body).group(1)

        mismatch = recipient.post(path, {"csrfmiddlewaretoken": csrf,
            "password1": "Member-long-unique-2841", "password2": "Member-long-unique-2842"},
            HTTP_HOST="127.0.0.1", HTTP_REFERER=f"http://127.0.0.1:8000{path}")
        self.assertContains(mismatch, "Passwords do not match")
        csrf = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', mismatch.content.decode()).group(1)
        invalid = recipient.post(path, {"csrfmiddlewaretoken": csrf, "password1": "short", "password2": "short"},
            HTTP_HOST="127.0.0.1", HTTP_REFERER=f"http://127.0.0.1:8000{path}")
        self.assertEqual(invalid.status_code, 200)
        self.assertContains(invalid, "at least 8 characters")
        self.assertEqual(m.Invitation.objects.get(email="ada@example.test").status, m.Invitation.Status.OUTSTANDING)
        csrf = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', invalid.content.decode()).group(1)

        password = "Member-long-unique-2841"
        activated = recipient.post(path, {"csrfmiddlewaretoken": csrf, "password1": password, "password2": password},
            HTTP_HOST="127.0.0.1", HTTP_REFERER=f"http://127.0.0.1:8000{path}")
        self.assertRedirects(activated, reverse("login"), fetch_redirect_response=False)
        invitation = m.Invitation.objects.get(email="ada@example.test")
        self.assertEqual(invitation.status, m.Invitation.Status.ACCEPTED)
        assignment = RoleAssignment.objects.get(identity=invitation.account)
        self.assertEqual((assignment.role, assignment.scope), (Role.MEMBER, Scope.ECOSYSTEM))
        self.assertTrue(invitation.account.user.check_password(password))
        membership = m.Membership.objects.get(identity=invitation.account)
        self.assertEqual(membership.scope, Scope.ECOSYSTEM)
        self.assertEqual(membership.activated_at, invitation.accepted_at)
        self.assertEqual(m.Profile.objects.get(identity=invitation.account).phone, "08012345678")
        self.assertEqual(invitation.account.user.get_full_name(), "Ada Lovelace")
        self.assertEqual(invitation.account.email, "ada@example.test")

        sign_in = recipient.get(reverse("login"), HTTP_HOST="127.0.0.1")
        self.assertContains(sign_in, "Your DigiNorth account is active")
        csrf = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', sign_in.content.decode()).group(1)
        logged_in = recipient.post(reverse("login"), {"csrfmiddlewaretoken": csrf,
            "email": "ada@example.test", "password": password}, HTTP_HOST="127.0.0.1",
            HTTP_REFERER="http://127.0.0.1:8000/login/")
        self.assertRedirects(logged_in, reverse("dashboard"), fetch_redirect_response=False)
        dashboard = recipient.get(reverse("dashboard"), HTTP_HOST="127.0.0.1")
        self.assertRegex(dashboard.content.decode(), r"Good (morning|afternoon|evening), Ada")
        self.assertTrue(dashboard.context["onboarding"]["steps"][0]["done"])
        self.assertEqual(dashboard.context["onboarding"]["steps"][0]["date"], invitation.accepted_at)
        self.assertContains(self.client.get(reverse("invitations:history")), "Accepted")
        self.assertContains(self.client.get(reverse("people:index")), "ada@example.test")
        self.assertEqual(self.client.get("/dashboard/").context["metrics"][0][1], 1)

        reused = recipient.get(path, HTTP_HOST="127.0.0.1")
        self.assertContains(reused, "Invitation already accepted", status_code=400)
        recipient.logout()
        login_page = recipient.get(reverse("login"), HTTP_HOST="127.0.0.1")
        csrf = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', login_page.content.decode()).group(1)
        reused_post = recipient.post(path, {"csrfmiddlewaretoken": csrf, "password1": password, "password2": password},
            HTTP_HOST="127.0.0.1", HTTP_REFERER=f"http://127.0.0.1:8000{path}")
        self.assertContains(reused_post, "Invitation already accepted", status_code=400)
        send.assert_called_once()

    @override_settings(DEBUG=True, PUBLIC_BASE_URL="http://127.0.0.1:8000", RESEND_API_KEY="re_test",
                       RESEND_DOMAIN="example.test", RESEND_FROM_EMAIL="invites@example.test")
    def test_resend_rotates_the_link_and_only_the_latest_token_is_accepted(self):
        with patch("resend.Emails.send", side_effect=(
            SimpleNamespace(id="first-email"), SimpleNamespace(id="second-email"),
        )) as send:
            self.client.post(reverse("invitations:new"), {**self.draft_data(), "submit_action": "send"})
            invitation = m.Invitation.objects.get(email="ada@example.test")
            first_email = send.call_args.args[0]
            first_url = re.search(r'href="([^"]+)"', first_email["html"]).group(1)

            response = self.client.post(reverse("invitations:action", args=[invitation.pk, "resend"]))

        self.assertRedirects(response, reverse("invitations:history"), fetch_redirect_response=False)
        invitation.refresh_from_db()
        latest_email = send.call_args.args[0]
        latest_url = re.search(r'href="([^"]+)"', latest_email["html"]).group(1)
        latest_token = urlsplit(latest_url).path.rstrip("/").rsplit("/", 1)[1]

        self.assertEqual(send.call_count, 2)
        self.assertNotEqual(first_url, latest_url)
        self.assertIn(latest_url, latest_email["text"].splitlines())
        self.assertTrue(token_matches(invitation, latest_token))
        self.assertContains(self.client.get(urlsplit(first_url).path), "Invalid invitation", status_code=400)
        self.assertEqual(self.client.get(urlsplit(latest_url).path).status_code, 200)

    def test_missing_and_invalid_links_return_a_helpful_page(self):
        self.assertContains(self.client.get(reverse("invitations:missing_token")), "Missing invitation token", status_code=400)
        with self.assertLogs("django.request", level="WARNING") as logs:
            invalid = "fixture-invalid-token"
            response = self.client.get(reverse("invitations:accept", args=[invalid]))
        self.assertContains(response, "Invalid invitation", status_code=400)
        self.assertNotIn(invalid, logs.output[0])

    def test_public_origin_rejects_localhost_lookalikes_and_incomplete_configuration(self):
        for url in ("http://localhost.example.test:8000", "https://example.test/invitations/",
                    "https://example.test?next=1", "http://127.0.0.1:invalid", "https://user@example.test"):
            with self.subTest(url=url), self.assertRaises(ImproperlyConfigured):
                public_origin(url, debug=True)
        with self.assertRaises(ImproperlyConfigured):
            public_origin("https://127.0.0.1", debug=False)
        self.assertEqual(public_origin("https://members.example.test/", debug=False), "https://members.example.test")

    def test_existing_account_gets_clear_error_without_password_change(self):
        existing_user = get_user_model().objects.create_user("already", password="Existing-password-7891")
        identity = EmailIdentity.objects.create(user=existing_user, email="existing@example.test")
        profile = m.Profile.objects.create(identity=identity, phone="1234567", biography="Existing information")
        token, token_hash = new_token()
        m.Invitation.objects.create(first_name="Existing", last_name="Person", email="existing@example.test",
            scope=Scope.ECOSYSTEM, invited_by=self.manager, status=m.Invitation.Status.OUTSTANDING,
            token_hash=token_hash, expires_at=timezone.now() + timedelta(hours=72))
        response = self.client.post(reverse("invitations:accept", args=[token]), {
            "password1": "Member-long-unique-2841", "password2": "Member-long-unique-2841",
        })
        self.assertContains(response, "An account already exists for this invited email address")
        existing_user.refresh_from_db()
        self.assertTrue(existing_user.check_password("Existing-password-7891"))
        profile.refresh_from_db()
        self.assertEqual((profile.phone, profile.biography), ("1234567", "Existing information"))
        self.assertEqual(m.Profile.objects.filter(identity=identity).count(), 1)
        self.assertFalse(m.Invitation.objects.get(token_hash=token_hash).account_id)

    def test_failed_profile_initialisation_rolls_back_activation(self):
        token, token_hash = new_token()
        invitation = m.Invitation.objects.create(
            first_name="Ada", last_name="Lovelace", email="ada@example.test", scope=Scope.ECOSYSTEM,
            invited_by=self.manager, status=m.Invitation.Status.OUTSTANDING,
            token_hash=token_hash, expires_at=timezone.now() + timedelta(hours=72),
        )
        with patch("config.people.invitation_views.m.Profile.objects.get_or_create", side_effect=IntegrityError):
            response = self.client.post(reverse("invitations:accept", args=[token]), {
                "password1": "Member-long-unique-2841", "password2": "Member-long-unique-2841",
            })
        self.assertEqual(response.status_code, 200)
        invitation.refresh_from_db()
        self.assertEqual(invitation.status, m.Invitation.Status.OUTSTANDING)
        self.assertIsNone(invitation.person_id)
        self.assertFalse(EmailIdentity.objects.filter(email=invitation.email).exists())
        self.assertFalse(get_user_model().objects.filter(username=invitation.email).exists())

    def test_expired_and_revoked_invitation_links_are_rejected(self):
        for status, expires, expected in (
            (m.Invitation.Status.OUTSTANDING, timezone.now() - timedelta(seconds=1), "Invitation expired"),
            (m.Invitation.Status.REVOKED, timezone.now() + timedelta(hours=1), "Invitation revoked"),
        ):
            token, token_hash = new_token()
            invite = m.Invitation.objects.create(first_name="Grace", last_name="Hopper",
                email=f"{status}@example.test", scope=Scope.ECOSYSTEM, invited_by=self.manager,
                status=status, token_hash=token_hash, expires_at=expires)
            response = self.client.get(reverse("invitations:accept", args=[token]))
            self.assertContains(response, expected, status_code=400)
            invite.refresh_from_db()
            self.assertNotEqual(invite.status, m.Invitation.Status.ACCEPTED)

    def test_management_invitation_url_denied_without_management_role(self):
        member_user = get_user_model().objects.create_user("member", password="x")
        member_identity = EmailIdentity.objects.create(user=member_user, email="member@example.test")
        RoleAssignment.objects.create(identity=member_identity, role=Role.MEMBER, scope=Scope.ECOSYSTEM, is_default=True)
        self.client.force_login(member_user)
        self.assertEqual(self.client.get(reverse("invitations:history")).status_code, 403)

    def test_authenticated_appointment_acceptance_decline_and_activation_lifecycle(self):
        """An appointment never enables its workspace before its holder confirms it."""
        m.WorkspaceGrant.objects.create(workspace=self.manager, capability=m.Capability.APPOINT)
        recipient_user = get_user_model().objects.create_user(
            "appointment-recipient", email="recipient@example.test", password="Old-password-2841",
            first_name="Ada",
        )
        recipient_identity = EmailIdentity.objects.create(user=recipient_user, email=recipient_user.email)
        membership = m.Membership.objects.create(identity=recipient_identity, scope=Scope.ECOSYSTEM)
        assignment = RoleAssignment.objects.create(
            identity=recipient_identity, role=Role.AMBASSADOR, scope=Scope.ECOSYSTEM, active=False,
        )
        appointment = m.Appointment.objects.create(
            assignment=assignment, appointed_by=self.manager, responsibility="Support members",
            reason="Approved", effective=timezone.localdate(), status=m.AppointmentStatus.PENDING,
        )
        token = prepare_appointment_send(appointment)
        appointment.save(update_fields=["token_hash", "expires_at"])
        review_url = reverse("invitations:appointment_review", args=[token])
        activate_url = reverse("invitations:appointment_activate", args=[token])

        outsider = Client()
        outsider.force_login(self.identity.user)
        self.assertEqual(outsider.get(review_url).status_code, 403)

        recipient = Client()
        recipient.force_login(recipient_user)
        self.assertEqual(recipient.get(review_url).status_code, 200)
        accepted = recipient.post(review_url, {"decision": "accept"})
        self.assertRedirects(accepted, activate_url, fetch_redirect_response=False)
        appointment.refresh_from_db()
        assignment.refresh_from_db()
        self.assertEqual(appointment.status, m.AppointmentStatus.AWAITING_ACTIVATION)
        self.assertFalse(assignment.active)
        self.assertEqual(recipient.post(activate_url, {
            "password1": "New-appointment-password-2841", "password2": "New-appointment-password-2841x",
        }).status_code, 200)
        activated = recipient.post(activate_url, {
            "password1": "New-appointment-password-2841", "password2": "New-appointment-password-2841",
        })
        self.assertRedirects(activated, reverse("dashboard"), fetch_redirect_response=False)
        appointment.refresh_from_db()
        assignment.refresh_from_db()
        recipient_user.refresh_from_db()
        self.assertEqual(appointment.status, m.AppointmentStatus.ACTIVE)
        self.assertTrue(assignment.active)
        self.assertTrue(recipient_user.check_password("New-appointment-password-2841"))
        self.assertIsNotNone(appointment.accepted_at)
        self.assertIsNotNone(appointment.activated_at)
        self.assertFalse(appointment.token_hash)
        self.assertTrue(Notice.objects.filter(workspace=self.manager, event_key=f"appointment:{appointment.pk}:activated").exists())

        # Re-establish the browser session after the password change before
        # exercising a second, independent appointment decision.
        recipient.force_login(recipient_user)

        declined_assignment = RoleAssignment.objects.create(
            identity=recipient_identity, role=Role.MANAGEMENT, scope=Scope.ECOSYSTEM, active=False,
        )
        declined = m.Appointment.objects.create(
            assignment=declined_assignment, appointed_by=self.manager, responsibility="Coordinate operations",
            reason="Approved", effective=timezone.localdate(), status=m.AppointmentStatus.PENDING,
        )
        declined_token = prepare_appointment_send(declined)
        declined.save(update_fields=["token_hash", "expires_at"])
        decline_response = recipient.post(reverse("invitations:appointment_review", args=[declined_token]), {"decision": "decline"})
        self.assertRedirects(decline_response, reverse("dashboard"), fetch_redirect_response=False)
        declined.refresh_from_db()
        declined_assignment.refresh_from_db()
        self.assertEqual(declined.status, m.AppointmentStatus.DECLINED)
        self.assertFalse(declined_assignment.active)
        self.assertFalse(declined.token_hash)
        self.assertTrue(Notice.objects.filter(workspace=self.manager, event_key=f"appointment:{declined.pk}:declined").exists())
