"""Not everyone has an idea when they apply: the idea step can be skipped, and the idea proposal PDF is optional."""
from urllib.parse import urlsplit
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from config.accounts.models import Role, Scope
from config.people import models as m
from config.test_people import workspace

IDEA = {"title": "Irrigation", "category": "Agriculture", "problem": "Water supply", "solution": "Sensors", "stage": "Prototype",
        "audience": "Farmers", "importance": "Water use", "difference": "Local data", "support": ["Market research"], "team": 1,
        "collaboration": "Yes", "start": "Now"}
COMMITMENT = {"motivation": "Collaborate", "hours": 4, "availability": "Flexible", "mode": "Hybrid", "processing": True,
              "guidelines": True, "updates": "no", "goals": "Build", "contribution": "Testing", "activities": ["Community events"],
              "beginner_support": "Guidance"}


class IdeaLaterTests(TestCase):
    def setUp(self):
        super().setUp()
        from config.behaviour.features import set_feature
        # The longer form (its switch-off path); test_easystart covers the short one.
        set_feature("short_join", False)

    def start(self, email="later@example.test"):
        """Register, set the password from the emailed link, and choose Idea development: the next step is the idea step."""
        personal = {"full_name": "Ada Musa", "email": email, "phone": "+234 800 1234567", "institution": "KASU",
                    "field": "Engineering", "current_status": "Undergraduate"}
        with patch("config.people.intake.deliver_email", return_value={"id": "provider-id"}) as mail, self.captureOnCommitCallbacks(execute=True):
            self.client.post("/join/", {**personal, "consent": "on"})
        token_path = urlsplit(mail.call_args.args[3].split()[-1]).path
        password = "Fixture-passphrase-94753"
        self.assertEqual(self.client.post(token_path, {"password1": password, "password2": password}).status_code, 302)
        self.assertRedirects(self.client.post(reverse("portal-step", args=["interests"]), {"interests": ["Idea development"]}),
                             reverse("portal-step", args=["idea"]))
        return m.ApplicantIntake.objects.get(email=email)

    def finish(self, review):
        self.assertRedirects(self.client.post(reverse("portal-step", args=["commitment"]), COMMITMENT), reverse("portal-step", args=["review"]))
        with patch("config.people.portal.deliver_email", return_value={"id": "x"}), self.captureOnCommitCallbacks(execute=True):
            self.assertRedirects(self.client.post(reverse("portal-step", args=["review"]), review), reverse("portal-received"))
        return m.PortalApplication.objects.get()

    def test_skipping_the_idea_sends_the_application_without_an_idea_or_a_proposal(self):
        row = self.start()
        page = self.client.get(reverse("portal-step", args=["idea"]))
        self.assertContains(page, "No idea yet?")
        self.assertContains(page, 'name="skip" value="later"')
        self.assertRedirects(self.client.post(reverse("portal-step", args=["idea"]), {"skip": "later"}),
                             reverse("portal-step", args=["commitment"]))
        row.refresh_from_db()
        self.assertEqual(row.draft["idea"], {"later": True})
        self.assertIn("idea", row.confirmed)
        self.assertContains(self.client.get(reverse("intake-checklist")), "Your project idea (skipped for now)")
        self.assertRedirects(self.client.post(reverse("portal-step", args=["commitment"]), COMMITMENT), reverse("portal-step", args=["review"]))
        review = self.client.get(reverse("portal-step", args=["review"]))
        self.assertContains(review, "Not yet. You can share one after you join, from My ideas")
        self.assertNotContains(review, 'name="attachment"')
        with patch("config.people.portal.deliver_email", return_value={"id": "x"}), self.captureOnCommitCallbacks(execute=True):
            self.assertRedirects(self.client.post(reverse("portal-step", args=["review"]), {}), reverse("portal-received"))
        app = m.PortalApplication.objects.get()
        self.assertEqual(app.interests, ["Idea development"])
        self.assertFalse(hasattr(app, "idea"))
        self.assertFalse(m.PortalAttachment.objects.exists())
        self.assertIn("No idea yet", app.events.get().note)

        manager = workspace("reviewer", Role.MANAGEMENT, Scope.ECOSYSTEM)
        m.WorkspaceGrant.objects.create(workspace=manager, capability=m.Capability.REVIEW)
        self.client.force_login(manager.identity.user)
        detail = self.client.get(reverse("portal-detail", args=[app.pk]))
        self.assertContains(detail, "Not yet. They chose to share one when they&#x27;re ready.")
        self.assertNotContains(detail, "Problem clarity and impact")

    def test_an_idea_is_sent_without_a_proposal_when_they_have_none(self):
        self.start()
        self.assertRedirects(self.client.post(reverse("portal-step", args=["idea"]), IDEA), reverse("portal-step", args=["commitment"]))
        self.assertRedirects(self.client.post(reverse("portal-step", args=["commitment"]), COMMITMENT), reverse("portal-step", args=["review"]))
        self.assertContains(self.client.get(reverse("portal-step", args=["review"])), "Idea proposal (PDF, up to 2 MB, optional)")
        app = self.finish({})
        self.assertEqual(app.idea.title, "Irrigation")
        self.assertFalse(m.PortalAttachment.objects.exists())

    def test_someone_who_skipped_can_still_add_their_idea_and_a_proposal(self):
        row = self.start()
        self.client.post(reverse("portal-step", args=["idea"]), {"skip": "later"})
        self.assertContains(self.client.get(reverse("portal-step", args=["idea"])), "You chose to share your idea later.")
        self.assertRedirects(self.client.post(reverse("portal-step", args=["idea"]), IDEA), reverse("portal-step", args=["commitment"]))
        row.refresh_from_db()
        self.assertEqual(row.draft["idea"]["title"], "Irrigation")
        app = self.finish({"attachment": SimpleUploadedFile("idea.pdf", b"%PDF-1.4\n%%EOF")})
        self.assertEqual(app.idea.title, "Irrigation")
        self.assertTrue(m.PortalAttachment.objects.filter(application=app).exists())

    def test_a_proposal_that_is_not_a_pdf_is_still_refused(self):
        self.start()
        self.client.post(reverse("portal-step", args=["idea"]), IDEA)
        self.client.post(reverse("portal-step", args=["commitment"]), COMMITMENT)
        page = self.client.post(reverse("portal-step", args=["review"]), {"attachment": SimpleUploadedFile("idea.pdf", b"not a pdf")})
        self.assertContains(page, "Choose a PDF of 2 MB or less.")
        self.assertFalse(m.PortalApplication.objects.exists())
