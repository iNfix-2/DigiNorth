"""Audience and Campaigns pages: the stages add up, filters narrow the list, a follow-up needs a fresh preview, and the public links work."""
from uuid import uuid4

from django.test import TestCase
from django.utils import timezone

from config.accounts.models import Role, Scope
from config.operations import models as m
from config.people.models import Capability, WorkspaceGrant
from config.test_people import workspace


class AudiencePagesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.manager = workspace("crm", Role.MANAGEMENT, Scope.ECOSYSTEM)
        for capability in Capability.values:
            WorkspaceGrant.objects.create(workspace=cls.manager, capability=capability)
        mail = m.SharedMail.objects.create(key=uuid4(), author=cls.manager.identity, workspace=cls.manager, individual=True,
                                           folder="sent", subject="Join us", body="Hello", html="<p>Hello</p>", unread=False)
        cls.campaign = m.OutreachCampaign.objects.create(mail=mail)
        now = timezone.now()
        cls.rows = []
        # Person 0 was only invited, Person 1 clicked, Person 2 clicked and registered.
        for number, (clicked, registered) in enumerate([(None, None), (now, None), (now, now)]):
            contact = m.MailContact.objects.create(name=f"Person {number}", email=f"p{number}@example.test")
            m.ContactAcquisition.objects.create(contact=contact, source="AFIT Outreach", institution="AFIT")
            delivery = m.MailDelivery.objects.create(mail=mail, email=contact.email, name=contact.name, status="delivered", sent_at=now, due=now)
            cls.rows.append(m.OutreachRecipient.objects.create(campaign=cls.campaign, contact=contact, delivery=delivery,
                                                               received=now, clicked=clicked, registered=registered))
        cls.never = m.MailContact.objects.create(name="Never Asked", email="never@example.test")

    def setUp(self):
        self.client.force_login(self.manager.identity.user)

    def names(self, response):
        return sorted(contact.name for contact in response.context["page"])

    def test_directory_counts_each_stage_and_filters(self):
        response = self.client.get("/dashboard/mail/audience/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["active_nav"], "Mail")
        counts = {label: value for label, value, _, _ in response.context["stats"]}
        self.assertEqual(counts, {"All contacts": 4, "Registered": 1, "Clicked, not registered": 1, "Invited, no click yet": 1,
                                  "Not contacted yet": 1, "Opted out": 0})
        self.assertEqual(self.names(self.client.get("/dashboard/mail/audience/?stage=clicked")), ["Person 1"])
        self.assertEqual(self.names(self.client.get("/dashboard/mail/audience/?stage=new")), ["Never Asked"])
        self.assertEqual(self.names(self.client.get("/dashboard/mail/audience/?source=AFIT+Outreach&q=Person+2")), ["Person 2"])
        self.assertEqual(self.client.get("/dashboard/mail/audience/?stage=unknown").context["stage"], "")

    def test_contact_page_tells_how_they_joined(self):
        response = self.client.get(f"/dashboard/mail/audience/{self.rows[2].contact_id}/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["stage"], "Registered")
        self.assertContains(response, "Clicked the email&#x27;s button")
        self.assertContains(response, "Registered from a campaign")
        self.assertContains(response, "The same day as the first invitation")

    def test_campaign_pages_show_the_funnel(self):
        response = self.client.get("/dashboard/mail/campaigns/")
        self.assertEqual(response.status_code, 200)
        row = response.context["rows"][0]
        self.assertEqual((row["invited"], row["clicked"], row["registered"], row["registered_share"]), (3, 2, 1, 33))
        detail = self.client.get(f"/dashboard/mail/campaigns/{self.campaign.pk}/?metric=clicked")
        steps = {step["key"]: step for step in detail.context["steps"]}
        self.assertEqual((steps["clicked"]["count"], steps["clicked"]["share"], steps["clicked"]["of"]), (2, 67, "delivered"))
        self.assertTrue(steps["clicked"]["current"])
        self.assertEqual(detail.context["page"].paginator.count, 2)
        growth = self.client.get("/dashboard/mail/campaigns/?growth=1&metric=registered")
        self.assertEqual(self.names(growth), ["Person 2"])

    def test_follow_up_needs_a_current_preview(self):
        saved = self.client.post(f"/dashboard/mail/campaigns/{self.campaign.pk}/?metric=unregistered_click",
                                 {"action": "save", "name": "Clicked only"})
        audience = m.SavedMailAudience.objects.get()
        self.assertRedirects(saved, f"/dashboard/mail/audiences/{audience.pk}/")
        letter = {"subject": "Still thinking?", "message": "Registration takes a few minutes.", "key": str(uuid4())}
        refused = self.client.post(saved.url, {**letter, "action": "send", "preview": "made-up"})
        self.assertEqual(refused.status_code, 200)
        self.assertEqual(m.OutreachCampaign.objects.count(), 1)
        preview = self.client.post(saved.url, {**letter, "action": "preview"})
        self.assertEqual([c.name for c in preview.context["eligible"]], ["Person 1"])
        self.assertContains(preview, "Send to 1 person")
        changed = self.client.post(saved.url, {**letter, "subject": "Changed", "action": "send", "preview": preview.context["preview"]})
        self.assertContains(changed, "The preview changed or expired")
        sent = self.client.post(saved.url, {**letter, "action": "send", "preview": preview.context["preview"]})
        follow = m.OutreachCampaign.objects.latest("pk")
        self.assertRedirects(sent, f"/dashboard/mail/campaigns/{follow.pk}/")
        self.assertEqual(list(follow.audience.values_list("contact__name", flat=True)), ["Person 1"])

    def test_public_links_and_opting_out(self):
        row = self.rows[0]
        page = self.client.get(f"/outreach/{row.token}/")
        self.assertContains(page, "invited to join DigiNorth")
        self.assertContains(page, f"/outreach/{row.token}/stop/")
        stopped = self.client.post(f"/outreach/{row.token}/stop/")
        self.assertContains(stopped, "any more of these emails")
        self.assertTrue(m.OutreachOptOut.objects.filter(email=row.delivery.email).exists())
        self.assertEqual(self.names(self.client.get("/dashboard/mail/audience/?stage=stopped")), ["Person 0"])
        self.assertEqual(self.client.get("/outreach/00000000-0000-0000-0000-000000000000/").status_code, 404)
