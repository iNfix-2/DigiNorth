"""Finding Shared links: the Insights page and the search (Ctrl K) lead to it, for exactly the people who can open it
(ecosystem management that is not a development-only account), and for nobody else."""
from django.test import TestCase, override_settings
from django.urls import reverse

from config.accounts.models import Role, Scope
from config.guide.palette import actions
from config.test_people import workspace


def titles(who):
    return {row["title"]: row["url"] for row in actions(who, [], can_edit=True)}


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class FindSharedLinksTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.manager = workspace("findmanager", Role.MANAGEMENT, Scope.ECOSYSTEM)
        cls.academy = workspace("findacademy", Role.MANAGEMENT, Scope.ACADEMY)
        cls.member = workspace("findmember", Role.MEMBER, Scope.ECOSYSTEM)

    def sign_in(self, who):
        self.client.force_login(who.identity.user)
        session = self.client.session
        session["active_workspace_id"] = who.pk
        session.save()

    def test_search_offers_shared_links_to_ecosystem_management(self):
        found = titles(self.manager)
        self.assertEqual(found["Shared links"], reverse("share-links"))
        self.assertEqual(found["Make a shared link"], reverse("share-links") + "#new-link")

    def test_search_does_not_offer_it_to_people_who_cannot_open_it(self):
        for who in (self.academy, self.member):
            self.assertNotIn("Shared links", titles(who))
            self.assertNotIn("Make a shared link", titles(who))
        self.manager.identity.development_only = True
        self.assertNotIn("Shared links", titles(self.manager))

    def test_insights_page_has_the_button_and_the_form_has_its_anchor(self):
        self.sign_in(self.manager)
        page = self.client.get(reverse("operations:index", args=["insights"]))
        self.assertContains(page, f'href="{reverse("share-links")}"')
        self.assertContains(self.client.get(reverse("share-links")), 'id="new-link"')

    def test_insights_page_has_no_button_for_a_member(self):
        self.sign_in(self.member)
        page = self.client.get(reverse("operations:index", args=["insights"]))
        self.assertNotContains(page, f'href="{reverse("share-links")}"')
