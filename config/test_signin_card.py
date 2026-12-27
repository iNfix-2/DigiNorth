"""The sign-in pages use the approved design's centred card (Design_Reference screen 07) and keep every real way in."""

from django.test import TestCase, override_settings

from config.test_acceptance import DEMO_TOOLS, Controls

PAGES = ("/login/", "/login/?next=/dashboard/projects/question/1/", "/login/reset/", "/login/link/", "/login/setup/")


class SignInCardTests(TestCase):
    def page(self, path):
        response = self.client.get(path, HTTP_HOST="127.0.0.1")
        self.assertEqual(response.status_code, 200, path)
        return response.content.decode()

    def test_every_signed_out_page_is_one_card_with_the_mark_inside_and_no_photo(self):
        for digimail in (True, False):
            with self.subTest(digimail=digimail), override_settings(DIGIMAIL_LOGIN_ENABLED=digimail):
                for path in PAGES:
                    body = self.page(path)
                    self.assertIn('<main class="auth" data-layout="card">', body, path)
                    card = body.split('<section class="auth-card"', 1)[1]
                    self.assertIn('class="brand"', card.split("</a>", 1)[0], path)
                    self.assertNotIn("auth-photo", body, path)
                    self.assertNotIn("members-810.webp", body, path)
                    self.assertIn("/static/css/auth.css?v=signin-card-20261223", body, path)
                    for word in DEMO_TOOLS:
                        self.assertNotIn(word, body, path)
                    check = Controls()
                    check.feed(body)
                    self.assertEqual(check.result(), [], path)

    def test_the_sign_in_card_keeps_every_way_in(self):
        common = ('name="email"', 'name="password"', 'name="remember"', "Keep me signed in", "Forgot password?",
                  "Sign In", "Email me a sign-in link", "Get a setup link", "Apply to join DigiNorth")
        with override_settings(DIGIMAIL_LOGIN_ENABLED=True):
            body = self.page("/login/")
            for text in common + ("Sign in with DigiMail", "Create account with DigiMail"):
                self.assertIn(text, body)
            self.assertEqual(body.count('class="auth-or"'), 1)
        with override_settings(DIGIMAIL_LOGIN_ENABLED=False):
            body = self.page("/login/")
            for text in common:
                self.assertIn(text, body)
            self.assertNotIn("Sign in with DigiMail", body)
            self.assertEqual(body.count('class="auth-or"'), 1)

    def test_a_destination_from_an_email_still_rides_through_every_way_in(self):
        with override_settings(DIGIMAIL_LOGIN_ENABLED=True):
            body = self.page("/login/?next=/dashboard/projects/question/1/")
        self.assertIn("Sign in to answer a project question.", body)
        self.assertEqual(body.count('<input type="hidden" name="next" value="/dashboard/projects/question/1/">'), 2)
        self.assertIn("/login/link/?next=/dashboard/projects/question/1/", body.replace("%2F", "/"))
