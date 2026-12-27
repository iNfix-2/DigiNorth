import time
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from joserfc import jwt
from joserfc.jwk import RSAKey

from .digimail_logout import LOGOUT_EVENT
from .models import DigiMailIdentity, DigiMailSession


@override_settings(DIGIMAIL_LOGIN_ENABLED=True, DIGIMAIL_ISSUER='https://mail.example.org/identity',
                   DIGIMAIL_CLIENT_ID='diginorth-test')
class DigiMailLogoutTests(TestCase):
    def test_signed_notification_ends_prior_identity_sessions_and_is_idempotent(self):
        user = get_user_model().objects.create_user('member')
        identity = DigiMailIdentity.objects.create(user=user, issuer='https://mail.example.org/identity', subject='74')
        browser = Client()
        browser.force_login(user)
        previous = browser.session.session_key
        now = int(time.time())
        DigiMailSession.objects.create(identity=identity, session_id=previous, issued_at=now - 30)
        future_browser = Client()
        future_browser.force_login(user)
        subsequent = future_browser.session.session_key
        DigiMailSession.objects.create(identity=identity, session_id=subsequent, issued_at=now)
        key = RSAKey.generate_key(2048, {'kid': 'test-key'})
        claims = {
            'iss': identity.issuer, 'sub': identity.subject, 'iat': now, 'exp': now + 120,
            'logout_at': now - 5, 'aud': 'diginorth-test', 'jti': 'test-logout-id', 'events': {LOGOUT_EVENT: {}},
        }
        uri = reverse('hub:digimail-backchannel-logout')
        with patch('config.accounts.digimail_logout.oauth_client') as client:
            client.return_value.fetch_jwk_set.return_value = {'keys': [key.as_dict(private=False)]}
            header = {'alg': 'RS256', 'kid': 'test-key', 'typ': 'logout+jwt'}
            wrong_audience = jwt.encode(header, {**claims, 'aud': 'another-app'}, key)
            self.assertEqual(self.client.post(uri, 'logout_token=' + wrong_audience,
                                             content_type='application/x-www-form-urlencoded').status_code, 400)
            self.assertTrue(Session.objects.filter(pk=previous).exists())
            token = jwt.encode(header, claims, key)
            body = 'logout_token=' + token
            self.assertEqual(self.client.post(uri, body, content_type='application/x-www-form-urlencoded').status_code, 204)
            self.assertFalse(Session.objects.filter(pk=previous).exists())
            self.assertTrue(Session.objects.filter(pk=subsequent).exists())
            self.assertEqual(self.client.post(uri, body, content_type='application/x-www-form-urlencoded').status_code, 204)
            self.assertTrue(Session.objects.filter(pk=subsequent).exists())
