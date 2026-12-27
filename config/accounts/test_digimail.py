import time
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from .access import WORKSPACE_SESSION_KEY
from .digimail import PENDING
from .models import DigiMailIdentity, EmailIdentity, Role, RoleAssignment, Scope


@override_settings(DIGIMAIL_LOGIN_ENABLED=True)
class DigiMailLinkTests(TestCase):
    issuer = 'https://m.digi02.org/identity'

    def setUp(self):
        self.member = get_user_model().objects.create_user('member', password='Member-test-password-40')

    def callback(self, subject='25', link_user=None, state='valid', email=None, verified=True, popup='',
                 mailbox_created=None, name=None):
        session = self.client.session
        session[PENDING] = {'state': 'valid', 'started': time.time(), 'link_user': link_user,
                            'popup': popup}
        session.save()
        with patch('config.accounts.digimail.oauth_client') as oauth:
            oauth.return_value.authorize_access_token.return_value = {
                'userinfo': {'iss': self.issuer, 'sub': subject, 'email': email, 'email_verified': verified,
                             'digimail_mailbox_created': mailbox_created, 'name': name},
            }
            response = self.client.get(reverse('hub:digimail-callback'), {'state': state, 'code': 'example'})
        return response

    def test_link_then_sign_in_with_existing_account(self):
        self.client.force_login(self.member)
        self.assertRedirects(self.callback(link_user=str(self.member.pk)), reverse('hub:digimail-settings'),
                             fetch_redirect_response=False)
        self.assertEqual(DigiMailIdentity.objects.get(user=self.member).subject, '25')
        self.client.logout()
        self.assertRedirects(self.callback(), reverse('hub:home'), fetch_redirect_response=False)
        self.assertEqual(self.client.session['_auth_user_id'], str(self.member.pk))

    def approval_for_member(self):
        from config.people.models import ApplicantIntake, RegistrationApproval
        identity = EmailIdentity.objects.create(user=self.member, email='member@example.test')
        boss = get_user_model().objects.create_user('boss')
        actor = RoleAssignment.objects.create(identity=EmailIdentity.objects.create(user=boss, email='boss@example.test'),
                                              role=Role.MANAGEMENT, scope=Scope.ECOSYSTEM)
        intake = ApplicantIntake.objects.create(email='member@example.test', name='Member', identity=identity)
        return RegistrationApproval.objects.create(intake=intake, actor=actor)

    def test_repeated_connect_page_is_a_success_not_a_conflict(self):
        # The phone browser gave up on the first try (which connected the account) and loaded the page again.
        approval = self.approval_for_member()
        DigiMailIdentity.objects.create(user=self.member, issuer=self.issuer, subject='25')
        self.client.force_login(self.member)
        response = self.callback(link_user=str(self.member.pk), subject='25')
        self.assertRedirects(response, reverse('hub:digimail-settings'), fetch_redirect_response=False)
        shown = [str(m) for m in response.wsgi_request._messages]
        self.assertEqual(shown, ['DigiMail connected.'])
        approval.refresh_from_db()
        self.assertEqual(approval.issue, '')

    def test_digimail_connected_to_someone_else_is_still_flagged(self):
        approval = self.approval_for_member()
        other = get_user_model().objects.create_user('other')
        DigiMailIdentity.objects.create(user=other, issuer=self.issuer, subject='25')
        self.client.force_login(self.member)
        response = self.callback(link_user=str(self.member.pk), subject='25')
        self.assertEqual([str(m) for m in response.wsgi_request._messages], ['That DigiMail identity is already linked.'])
        self.assertFalse(DigiMailIdentity.objects.filter(user=self.member).exists())
        approval.refresh_from_db()
        self.assertTrue(approval.issue.startswith('DigiMail link conflict'))

    def test_unlinked_identity_and_invalid_state_do_not_create_a_session(self):
        self.assertRedirects(self.callback(), reverse('login'), fetch_redirect_response=False)
        self.assertNotIn('_auth_user_id', self.client.session)
        DigiMailIdentity.objects.create(user=self.member, issuer=self.issuer, subject='25')
        self.assertRedirects(self.callback(state='wrong'), reverse('login'), fetch_redirect_response=False)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_staff_cannot_use_member_hub_sign_in(self):
        DigiMailIdentity.objects.create(user=self.member, issuer=self.issuer, subject='25')
        self.member.is_staff = True
        self.member.save(update_fields=['is_staff'])
        self.assertRedirects(self.callback(), reverse('login'), fetch_redirect_response=False)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_create_account_gets_default_member_workspace_and_can_sign_in_again(self):
        email = 'new-member@m.digi02.org'
        self.assertRedirects(self.callback(email=email, name='Ada Lovelace'), reverse('dashboard'),
                             fetch_redirect_response=False)
        member = DigiMailIdentity.objects.get(issuer=self.issuer, subject='25').user
        self.assertEqual(member.email, email)
        self.assertEqual(member.get_full_name(), 'Ada Lovelace')
        self.assertFalse(member.has_usable_password())
        self.assertFalse(member.is_staff)
        self.assertFalse(member.is_superuser)
        workspace = member.email_identity.assignments.get()
        self.assertEqual(workspace.role, Role.MEMBER)
        self.assertEqual(workspace.scope, Scope.ECOSYSTEM)
        self.assertTrue(workspace.active)
        self.assertTrue(workspace.is_default)
        self.assertIsNotNone(member.email_identity.memberships.get(scope=Scope.ECOSYSTEM).activated_at)
        self.assertContains(self.client.get(reverse('hub:home')), 'Open my workspace')
        dashboard = self.client.get(reverse('dashboard'))
        self.assertTemplateUsed(dashboard, 'dashboards/member.html')
        self.assertRegex(dashboard.content.decode(), r'Good (morning|afternoon|evening), Ada')
        self.assertNotContains(dashboard, member.username)
        self.assertEqual(self.client.session[WORKSPACE_SESSION_KEY], workspace.pk)
        self.client.logout()
        self.assertRedirects(self.callback(name='Ada King'), reverse('dashboard'), fetch_redirect_response=False)
        self.assertEqual(self.client.session['_auth_user_id'], str(member.pk))
        self.assertEqual(member.email_identity.assignments.count(), 1)
        member.refresh_from_db()
        self.assertEqual(member.get_full_name(), 'Ada Lovelace')

    def test_a_newly_claimed_or_unverified_address_cannot_sign_in_to_an_existing_account(self):
        EmailIdentity.objects.create(user=self.member, email='existing@m.digi02.org')
        created = int(self.member.date_joined.timestamp())
        for email, verified, mailbox_created in [
            ('existing@m.digi02.org', True, None),
            ('existing@m.digi02.org', True, created),
            ('existing@m.digi02.org', False, created - 10),
            ('another@m.digi02.org', False, None),
        ]:
            with self.subTest(email=email, verified=verified, mailbox_created=mailbox_created):
                self.assertRedirects(self.callback(email=email, verified=verified, mailbox_created=mailbox_created),
                                     reverse('login'), fetch_redirect_response=False)
        self.assertFalse(DigiMailIdentity.objects.exists())
        self.assertEqual(get_user_model().objects.count(), 1)

    def test_existing_member_is_matched_on_first_sign_in(self):
        EmailIdentity.objects.create(user=self.member, email='Existing@m.digi02.org')
        created = int(self.member.date_joined.timestamp()) - 10
        self.assertRedirects(self.callback(email='existing@m.digi02.org', mailbox_created=created),
                             reverse('hub:home'), fetch_redirect_response=False)
        self.assertEqual(self.client.session['_auth_user_id'], str(self.member.pk))
        self.assertEqual(DigiMailIdentity.objects.get(user=self.member).subject, '25')
        self.assertEqual(get_user_model().objects.count(), 1)

    def test_popup_completion_requires_the_same_browser_session(self):
        popup = 'a' * 32
        url = reverse('hub:digimail-popup-status')
        self.client.session.save()
        pending = self.client.get(url, {'popup': popup})
        self.assertEqual(pending.json(), {'status': 'pending'})
        self.assertFalse(pending.cookies)
        self.member.username = 'digimail-' + 'a' * 32
        self.member.save(update_fields=['username'])
        email_identity = EmailIdentity.objects.create(user=self.member, email='existing@m.digi02.org')
        workspace = RoleAssignment.objects.create(
            identity=email_identity, scope=Scope.ECOSYSTEM, role=Role.MEMBER, is_default=True,
        )
        other = RoleAssignment.objects.create(identity=email_identity, scope=Scope.ACADEMY, role=Role.MEMBER)
        session = self.client.session
        session[WORKSPACE_SESSION_KEY] = other.pk
        session.save()
        DigiMailIdentity.objects.create(user=self.member, issuer=self.issuer, subject='25')
        result = self.callback(popup=popup, name='Grace Hopper')
        self.assertContains(result, 'Return to the DigiNorth tab')
        status = self.client.get(url, {'popup': popup})
        self.assertEqual(status.json(), {'status': 'success', 'destination': reverse('dashboard')})
        self.assertEqual(self.client.session[WORKSPACE_SESSION_KEY], workspace.pk)
        self.assertRegex(self.client.get(reverse('dashboard')).content.decode(), r'Good (morning|afternoon|evening), Grace')
        self.assertFalse(status.cookies)
        self.assertEqual(self.client.get(url, {'popup': 'b' * 32}).json(), {'status': 'pending'})
        self.client.logout()
        self.assertEqual(self.client.get(url, {'popup': popup}).json(), {'status': 'pending'})
