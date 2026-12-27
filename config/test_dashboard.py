from io import StringIO
from secrets import token_urlsafe
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from config.accounts.models import EmailIdentity, Role, RoleAssignment, Scope
from config.operations.models import Task
from config.people.access import memberships
from config.people.models import Capability, Invitation, Membership, WorkspaceGrant
from config.accounts.views import INVALID_CREDENTIALS

TEST_PASSWORD = token_urlsafe(24)


def provision(role, first_name, scope=Scope.ECOSYSTEM, development_only=False):
    email = f"{role}@example.test"
    user = get_user_model().objects.create_user(
        username=f"fixture-{role}", email=email, password=TEST_PASSWORD, first_name=first_name,
    )
    identity = EmailIdentity.objects.create(user=user, email=email, development_only=development_only)
    return RoleAssignment.objects.create(identity=identity, role=role, scope=scope, is_default=True)


class DashboardAuthTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.member = provision(Role.MEMBER, "Avery")
        cls.ambassador = provision(Role.AMBASSADOR, "Bailey", Scope.ACADEMY)
        cls.management = provision(Role.MANAGEMENT, "Casey")

    def sign_in(self, assignment, **fields):
        return self.client.post("/login/", {
            "email": assignment.identity.email.upper(), "password": TEST_PASSWORD, **fields,
        })

    def test_each_role_lands_on_unified_dashboard_with_authenticated_name(self):
        for assignment, title in (
            (self.member, r"Good (morning|afternoon|evening), Avery"),
            (self.ambassador, r"Good (morning|afternoon|evening), Bailey"),
            (self.management, "Your attention is needed"),
        ):
            with self.subTest(role=assignment.role):
                self.client = Client()
                self.assertRedirects(self.sign_in(assignment), "/dashboard/", fetch_redirect_response=False)
                response = self.client.get("/dashboard/")
                self.assertTemplateUsed(response, f"dashboards/{assignment.role}.html")
                self.assertContains(response, "/static/images/diginorth-logo.png")
                self.assertRegex(response.content.decode(), title)
                self.assertContains(response, assignment.identity.user.first_name)
                self.assertNotContains(response, "Demo data")
                self.assertIn("no-store", response.headers["Cache-Control"])

    def test_invalid_email_or_password_has_same_generic_message(self):
        for email, password in (("missing@example.test", TEST_PASSWORD), (self.member.identity.email, "wrong")):
            response = self.client.post("/login/", {"email": email, "password": password})
            self.assertContains(response, INVALID_CREDENTIALS)
            self.assertNotIn("_auth_user_id", self.client.session)

    def test_dashboard_rejects_anonymous_users_and_previews_are_removed(self):
        self.assertRedirects(self.client.get("/dashboard/"), "/login/?next=/dashboard/")
        for role in Role.values:
            self.assertEqual(self.client.get(f"/preview/{role}/").status_code, 404)

    def test_switching_rejects_other_users_roles_and_url_role_is_ignored(self):
        self.sign_in(self.member)
        self.assertEqual(self.client.get("/dashboard/workspace/").status_code, 405)
        response = self.client.post("/dashboard/workspace/", {"workspace": self.management.pk})
        self.assertEqual(response.status_code, 403)
        self.assertTemplateUsed(self.client.get("/dashboard/?role=management"), "dashboards/member.html")

    def test_switch_uses_authorised_scope_then_falls_back_after_revocation(self):
        second = RoleAssignment.objects.create(
            identity=self.member.identity, role=Role.AMBASSADOR, scope=Scope.ACADEMY,
        )
        self.sign_in(self.member)
        response = self.client.get("/dashboard/")
        self.assertTemplateUsed(response, "dashboards/member.html")
        self.assertContains(response, "Emerging Tech Academy")
        self.assertNotContains(response, f'name="workspace" value="{self.management.pk}"')

        response = self.client.post("/dashboard/workspace/", {"workspace": second.pk}, follow=True)
        self.assertTemplateUsed(response, "dashboards/ambassador.html")
        RoleAssignment.objects.filter(pk=second.pk).update(active=False)
        self.assertTemplateUsed(self.client.get("/dashboard/"), "dashboards/member.html")
        self.assertEqual(self.client.post("/dashboard/workspace/", {"workspace": second.pk}).status_code, 403)

    def test_revoking_last_role_blocks_dashboard(self):
        self.sign_in(self.management)
        self.client.get("/dashboard/")
        RoleAssignment.objects.filter(pk=self.management.pk).update(active=False)
        response = self.client.get("/dashboard/")
        self.assertContains(response, "Workspace access required", status_code=403)
        self.assertNotContains(response, "Your attention is needed", status_code=403)

    def test_login_switch_and_logout_require_csrf(self):
        self.client = Client(enforce_csrf_checks=True)
        self.assertEqual(self.sign_in(self.member).status_code, 403)
        self.client.get("/login/")
        token = self.client.cookies["csrftoken"].value
        self.assertEqual(self.sign_in(self.member, csrfmiddlewaretoken=token).status_code, 302)
        self.assertNotEqual(token, self.client.cookies["csrftoken"].value)
        self.assertEqual(self.client.get("/logout/").status_code, 405)
        self.assertEqual(self.client.post("/logout/").status_code, 403)
        self.assertEqual(self.client.post("/dashboard/workspace/", {"workspace": self.member.pk}).status_code, 403)
        token = self.client.cookies["csrftoken"].value
        response = self.client.post("/logout/", {"csrfmiddlewaretoken": token})
        self.assertRedirects(response, "/login/")
        self.assertRedirects(self.client.get("/dashboard/"), "/login/?next=/dashboard/")

    def test_remember_me_controls_browser_session_expiry(self):
        self.sign_in(self.member)
        self.assertTrue(self.client.session.get_expire_at_browser_close())
        self.client = Client()
        self.sign_in(self.member, remember="on")
        self.assertFalse(self.client.session.get_expire_at_browser_close())
        self.assertGreater(self.client.session.get_expiry_age(), 13 * 24 * 60 * 60)

    @patch("config.accounts.throttle.EMAIL_PER_IP_LIMIT", 2)
    def test_rate_limit_normalises_email_and_ignores_forwarded_header(self):
        for email in (self.member.identity.email, self.member.identity.email.upper()):
            self.client.post("/login/", {"email": email, "password": "wrong"})
        response = self.client.post(
            "/login/", {"email": self.member.identity.email, "password": TEST_PASSWORD},
            HTTP_X_FORWARDED_FOR="203.0.113.1",
        )
        self.assertContains(response, "Too many sign-in attempts", status_code=429)
        self.assertEqual(response.headers["Retry-After"], "900")

    @patch("config.accounts.throttle.IP_LIMIT", 2)
    def test_sign_in_limit_counts_each_visitor_behind_cloudflare_separately(self):
        def attempt(visitor, number, **extra):
            return self.client.post("/login/", {"email": f"person{number}@example.test", "password": "wrong"},
                                    HTTP_CF_CONNECTING_IP=visitor, **extra).status_code
        self.assertEqual([attempt("203.0.113.1", number) for number in range(3)], [200, 200, 429])
        self.assertEqual(attempt("203.0.113.2", 3), 200)
        # Outside the tunnel the header proves nothing, so it is ignored.
        self.assertEqual([attempt(f"203.0.113.{number}", number, REMOTE_ADDR="198.51.100.7") for number in range(10, 13)], [200, 200, 429])

    def test_pages_that_cannot_open_say_what_happened_and_offer_a_way_on(self):
        from django.template.loader import render_to_string
        self.sign_in(self.member)
        for address, words, status in (("/record/task/999/", "We can’t find that page", 404),
                                       ("/people/onboarding/", "You can’t open this page", 403)):
            response = self.client.get(address)
            self.assertContains(response, words, status_code=status)
            self.assertContains(response, "Open my dashboard", status_code=status)
        response = Client(enforce_csrf_checks=True).post("/login/", {"email": "a@example.test", "password": "x"})
        self.assertContains(response, "This page was open for too long", status_code=403)
        self.assertNotContains(response, "Open my dashboard", status_code=403)
        self.assertIn("The problem is on our side", render_to_string("500.html"))

    def test_management_reporting_period_handles_empty_and_invalid_data(self):
        self.sign_in(self.management)
        weekly = self.client.get("/dashboard/", {"period": "7"})
        self.assertEqual(weekly.context["period"], "7")
        self.assertIsNone(weekly.context["trend"])
        self.assertEqual(self.client.get("/dashboard/", {"period": "invalid"}).context["period"], "30")

    def test_management_member_count_includes_only_members_who_accepted_invitations(self):
        self.sign_in(self.management)
        response = self.client.get("/dashboard/")
        self.assertEqual(response.context["metrics"][1][1], 0)
        membership = self.member.identity.memberships.get(scope=Scope.ECOSYSTEM)
        invitation = Invitation.objects.create(
            first_name="Avery", email=self.member.identity.email, scope=Scope.ECOSYSTEM,
            invited_by=self.management, account=self.member.identity, person=membership,
            status=Invitation.Status.ACCEPTED,
        )
        response = self.client.get("/dashboard/")
        self.assertEqual(response.context["metrics"][1][1], 1)

        development_manager_user = get_user_model().objects.create_user(
            username="fixture-development-manager", email="development-manager@example.test",
        )
        development_manager_identity = EmailIdentity.objects.create(
            user=development_manager_user, email=development_manager_user.email, development_only=True,
        )
        development_manager = RoleAssignment.objects.create(
            identity=development_manager_identity, role=Role.MANAGEMENT, scope=Scope.ECOSYSTEM,
        )
        Invitation.objects.create(
            first_name="Avery", email=self.member.identity.email, scope=Scope.ECOSYSTEM,
            invited_by=development_manager, account=self.member.identity, person=membership,
            status=Invitation.Status.ACCEPTED,
        )
        visible_to_development_manager = memberships(development_manager)
        self.assertEqual(list(visible_to_development_manager), [membership])
        self.assertEqual(invitation.status, Invitation.Status.ACCEPTED)

        synthetic_user = get_user_model().objects.create_user(
            username="fixture-synthetic", email="synthetic@example.test", first_name="Synthetic",
        )
        synthetic = EmailIdentity.objects.create(
            user=synthetic_user, email=synthetic_user.email, development_only=True,
        )
        synthetic_membership = Membership.objects.create(identity=synthetic, scope=Scope.ECOSYSTEM)
        Invitation.objects.create(
            first_name="Synthetic", email=synthetic.email, scope=Scope.ECOSYSTEM,
            invited_by=self.management, account=synthetic, person=synthetic_membership,
            status=Invitation.Status.ACCEPTED,
        )
        response = self.client.get("/dashboard/")
        self.assertEqual(response.context["metrics"][1][1], 1)


class DashboardLiveDataTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.member = provision(Role.MEMBER, "Avery")
        cls.ambassador = provision(Role.AMBASSADOR, "Bailey", Scope.ACADEMY)
        cls.management = provision(Role.MANAGEMENT, "Casey")
        WorkspaceGrant.objects.create(workspace=cls.management, capability=Capability.WORK)

    def dashboard(self, assignment):
        self.client.force_login(assignment.identity.user)
        response = self.client.get("/dashboard/")
        self.client.logout()
        return response

    def test_empty_workspaces_render_zeroes_and_explicit_empty_states(self):
        member = self.dashboard(self.member)
        ambassador = self.dashboard(self.ambassador)
        management = self.dashboard(self.management)

        self.assertEqual([metric[1] for metric in member.context["metrics"]], [0, 0, 0, 0])
        self.assertEqual([metric[1] for metric in ambassador.context["metrics"]], [0, 0, 0, 0])
        self.assertEqual([metric[1] for metric in management.context["metrics"]], [1, 0, 0, 0, 0])
        self.assertContains(member, "Waiting for the team to schedule the next meeting.")
        self.assertContains(ambassador, "No open assignments.")
        self.assertContains(management, "No qualifying attendance in this period.")

    def test_dashboard_metrics_refresh_from_saved_scoped_records(self):
        Task.objects.create(
            scope=Scope.ECOSYSTEM, demo=False, created_by=self.management,
            title="Review submitted work", instructions="Review the supplied work.",
            deliverable="A written review", due=timezone.now(), assignee=self.member,
            reviewer=self.management, status=Task.Status.SUBMITTED,
        )

        member = self.dashboard(self.member)
        management = self.dashboard(self.management)
        ambassador = self.dashboard(self.ambassador)

        self.assertEqual(member.context["metrics"][0][1], 1)
        self.assertEqual(management.context["metrics"][4][1], 1)
        self.assertEqual(ambassador.context["metrics"][2][1], 0)

class DevelopmentAccountTests(TestCase):
    @override_settings(DEBUG=True, DIGINORTH_DEV_ACCOUNTS=False)
    def test_command_and_development_login_are_disabled_by_default(self):
        with self.assertRaises(CommandError):
            call_command("seed_dev_accounts", stdout=StringIO())
        assignment = provision(Role.MEMBER, "Dev", development_only=True)
        response = self.client.post("/login/", {"email": assignment.identity.email, "password": TEST_PASSWORD})
        self.assertContains(response, INVALID_CREDENTIALS)

    @override_settings(DIGINORTH_DEV_ACCOUNTS=True)
    def test_seeding_hashes_distinct_passwords_and_keeps_management_scoped(self):
        overrides = {f"DIGINORTH_{role.upper()}_PASSWORD": "" for role in Role.values}
        with override_settings(DEBUG=True), patch.dict("os.environ", overrides):
            output = StringIO()
            call_command("seed_dev_accounts", stdout=output)
            credentials = dict(line.split() for line in output.getvalue().splitlines())
            self.assertEqual(len(set(credentials.values())), 3)
            call_command("seed_dev_accounts", stdout=StringIO())
            management = EmailIdentity.objects.get(email="management@diginorth.test")
            self.assertTrue(management.user.check_password(credentials[management.email]))
            self.assertNotEqual(management.user.password, credentials[management.email])
            self.assertFalse(management.user.is_staff)
            self.assertFalse(management.user.is_superuser)
            self.assertEqual(management.assignments.get().role, Role.MANAGEMENT)
            response = self.client.post("/login/", {
                "email": management.email, "password": credentials[management.email],
            })
            self.assertEqual(response.status_code, 302)
        self.assertRedirects(self.client.get("/dashboard/"), "/login/?next=/dashboard/")


