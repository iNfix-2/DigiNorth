"""The public privacy, participation and account-deletion pages (restyled 27 Dec 2026)."""
import re

from django.test import TestCase
from django.urls import reverse


class PolicyPagesTests(TestCase):
    def page(self, name):
        response = self.client.get(reverse(name))
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_all_three_share_the_heading_band_and_link_to_each_other(self):
        for name, others in (("portal-policies", ("privacy", "delete-account")),
                             ("privacy", ("portal-policies", "delete-account")),
                             ("delete-account", ("privacy", "portal-policies"))):
            html = self.page(name)
            self.assertIn('class="policy-head"', html)
            self.assertIn('<body class="policy-page">', html)
            self.assertEqual(html.count("<h1>"), 1)
            related = html.split('class="policy-related"', 1)[1].split("</nav>", 1)[0]
            for other in others:
                self.assertIn(f'href="{reverse(other)}"', related)

    def test_participation_rules_are_all_there(self):
        html = self.page("portal-policies")
        for rule in ("Treat other participants respectfully", "Protect private ideas and information", "Credit contributors",
                     "Submit work you have permission to share", "Bullying", "Hate", "Sexual content", "Threats", "Scams",
                     "Sharing other people's private information", "Anything that harms a child",
                     "The team reviews reports and can hide content or end someone's membership.",
                     "Participation carries no guarantee of employment, funding or certification."):
            self.assertIn(rule, html)

    def test_privacy_contents_links_each_reach_a_section(self):
        html = self.page("privacy")
        toc = html.split('aria-label="On this page"', 1)[1].split("</nav>", 1)[0]
        targets = re.findall(r'href="#([a-z-]+)"', toc)
        self.assertEqual(len(targets), 8)
        for target in targets:
            self.assertIn(f'<section id="{target}"', html)
        self.assertIn("When you ask us to delete your account, we do so within 30 days.", html)
        self.assertIn("Detailed activity events are deleted after about 13 months.", html)
        self.assertIn("Last updated: 27 December 2026.", html)

    def test_delete_page_keeps_both_ways_and_the_prefilled_email(self):
        html = self.page("delete-account")
        self.assertIn("Tap Delete account.", html)
        self.assertEqual(html.count('href="mailto:admin@diginorth.net?subject=Delete%20my%20account"'), 2)
        self.assertIn("Within 30 days we delete your sign-in", html)
        self.assertIn("Work you completed with a project team may stay with that team without your name.", html)
