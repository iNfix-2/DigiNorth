"""Guidance: help answers, the welcome and tours remembered per account, problem reports, saved drafts, the Getting started list,
the Ctrl+K box, next-step messages, empty lists that explain themselves and the Guidance page only management can change."""
import json
import re
from datetime import timedelta
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from config.accounts.models import Role, Scope
from config.guide.after import with_next
from config.guide.models import GuideEvent, GuideProgress, HelpArticle, PageGuide, safe_link
from config.operations import models as m, policies as p
from config.operations.models import SharedMail
from config.people.models import Capability, WorkspaceGrant
from config.test_people import workspace


def config_of(response):
    """The settings the page hands to guide.js."""
    found = re.search(r'<script id="guide-config" type="application/json">(.*?)</script>', response.content.decode(), re.S)
    return json.loads(found.group(1))


class GuideTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.member = workspace("guidemember", Role.MEMBER)
        cls.manager = workspace("guidemanager", Role.MANAGEMENT, Scope.ECOSYSTEM)
        for capability in Capability.values:
            WorkspaceGrant.objects.create(workspace=cls.manager, capability=capability)
        cls.ambassador = workspace("guideambassador", Role.AMBASSADOR)
        cls.academy = workspace("guidelead", Role.MANAGEMENT)
        for capability in p.GRANTS.values():
            WorkspaceGrant.objects.create(workspace=cls.academy, capability=capability)

    def use(self, who):
        self.client.force_login(who.identity.user)

    def post(self, name, data):
        return self.client.post(reverse(name), json.dumps(data), content_type="application/json")

    def test_help_explains_the_page_and_answers_questions_for_the_role(self):
        self.use(self.member)
        data = self.client.get(reverse("guide-help"), {"page": "work"}).json()
        self.assertTrue(data["page"]["title"])
        self.assertNotIn("[[", data["page"]["purpose"])
        self.assertTrue(data["articles"])
        found = self.client.get(reverse("guide-help"), {"page": "work", "q": "how do I submit my task"}).json()["results"]
        self.assertEqual(found[0]["title"], "How do I submit my task?")
        self.assertEqual(GuideEvent.objects.filter(kind="help_search").count(), 1)
        # Management-only answers stay out of a member's results.
        titles = [a["title"] for a in self.client.get(reverse("guide-help"), {"q": "review applications"}).json()["results"]]
        self.assertNotIn("How do I review applications?", titles)
        # The Ctrl+K box asks as people type; those partial questions are not counted.
        self.client.get(reverse("guide-help"), {"q": "submit ta", "log": "0"})
        self.assertEqual(GuideEvent.objects.filter(kind="help_search").count(), 2)

    def test_welcome_folds_and_tours_are_remembered_with_the_account(self):
        # Members' Home follows the approved member design: nothing pops up over the first action; the tour stays in Help.
        self.use(self.member)
        member_home = config_of(self.client.get("/dashboard/"))
        self.assertIsNone(member_home["welcome"])
        self.assertTrue(member_home["welcome_tour"])
        self.use(self.ambassador)
        self.assertIsNotNone(config_of(self.client.get("/dashboard/"))["welcome"])
        self.assertEqual(self.post("guide-event", {"kind": "welcome_later", "page": "home"}).status_code, 200)
        self.assertIsNone(config_of(self.client.get("/dashboard/"))["welcome"])
        self.use(self.member)
        self.post("guide-event", {"kind": "fold", "page": "work"})
        self.assertIn("work", GuideProgress.objects.get(identity=self.member.identity).folded)
        self.post("guide-event", {"kind": "unfold", "page": "work"})
        self.assertNotIn("work", GuideProgress.objects.get(identity=self.member.identity).folded)
        self.post("guide-event", {"kind": "tour_finish", "detail": "welcome", "step": 6})
        self.assertIn("finished", GuideProgress.objects.get(identity=self.member.identity).tours["welcome"])
        self.assertEqual(self.post("guide-event", {"kind": "anything"}).status_code, 400)
        self.client.logout()
        self.assertEqual(self.post("guide-event", {"kind": "fold"}).status_code, 302)

    def test_getting_started_list_ticks_itself_and_matches_the_help_panel(self):
        self.use(self.member)
        journey = self.client.get("/dashboard/").context["journey"]
        done = {row["key"]: row["done"] for row in journey["items"]}
        self.assertTrue(done["account"])
        self.assertFalse(done["tour"])
        self.assertEqual(self.client.get(reverse("guide-help"), {"page": "home"}).json()["checklist"]["total"], journey["total"])
        self.post("guide-event", {"kind": "tour_finish", "detail": "welcome"})
        journey = self.client.get("/dashboard/").context["journey"]
        self.assertTrue(next(row for row in journey["items"] if row["key"] == "tour")["done"])
        self.assertRegex(self.client.get("/dashboard/").content.decode(), r"Good (morning|afternoon|evening), Guidemember")

    def test_problem_report_arrives_in_the_shared_inbox_and_is_limited(self):
        self.use(self.member)
        self.assertEqual(self.post("guide-report", {"message": "no"}).status_code, 400)
        response = self.post("guide-report", {"message": "The submit button does nothing", "page": "work", "url": "/work/"})
        self.assertEqual(response.status_code, 200)
        mail = SharedMail.objects.get(folder="inbox")
        self.assertEqual(mail.subject, "Problem report: The submit button does nothing")
        self.assertIn("guidemember@example.test", mail.body)
        self.assertIn("/work/", mail.body)
        for _ in range(4):
            self.post("guide-report", {"message": "Still broken today"})
        self.assertEqual(self.post("guide-report", {"message": "One report too many"}).status_code, 429)

    def test_drafts_are_kept_per_account_and_cleared(self):
        self.use(self.member)
        self.post("guide-draft", {"key": "idea-create", "values": {"title": "Solar kiosks"}, "step": 1})
        draft = self.client.get(reverse("guide-draft"), {"key": "idea-create"}).json()["draft"]
        self.assertEqual((draft["values"], draft["step"]), ({"title": "Solar kiosks"}, 1))
        self.use(self.manager)
        self.assertIsNone(self.client.get(reverse("guide-draft"), {"key": "idea-create"}).json()["draft"])
        self.use(self.member)
        self.post("guide-draft", {"key": "idea-create", "values": {}})
        self.assertIsNone(self.client.get(reverse("guide-draft"), {"key": "idea-create"}).json()["draft"])
        self.assertEqual(self.post("guide-draft", {"key": "big", "values": {f"f{i}": "x" * 8000 for i in range(6)}}).status_code, 400)
        for number in range(25):
            self.post("guide-draft", {"key": f"form-{number}", "values": {"a": "b"}})
        self.assertEqual(len(GuideProgress.objects.get(identity=self.member.identity).drafts), 20)

    def test_ctrl_k_offers_only_what_the_role_may_do(self):
        self.use(self.member)
        titles = {row["title"] for row in config_of(self.client.get("/dashboard/"))["actions"]}
        self.assertNotIn("New email campaign", titles)
        self.assertNotIn("Review applications", titles)
        self.use(self.manager)
        titles = {row["title"] for row in config_of(self.client.get("/dashboard/"))["actions"]}
        self.assertTrue({"New email campaign", "Write an email", "Guidance"} <= titles)
        self.use(self.ambassador)
        response = self.client.get("/dashboard/")
        self.assertEqual(response.status_code, 200)
        titles = {row["title"] for row in config_of(response)["actions"]}
        self.assertIn("My assigned members", titles)
        self.assertNotIn("Guidance", titles)

    def test_pages_explain_themselves_with_terms(self):
        self.use(self.manager)
        page = self.client.get("/dashboard/mail/campaigns/").content.decode()
        self.assertIn("About this page", page)
        self.assertIn('class="term-tip"', page)
        self.assertNotIn("[[", page)
        self.use(self.member)
        self.assertContains(self.client.get("/programs/"), "About this page")

    def test_empty_lists_say_why_and_what_to_do(self):
        self.use(self.member)
        self.assertContains(self.client.get("/work/?tab=submissions"), "You haven&#x27;t handed in any work yet.")
        self.assertContains(self.client.get("/work/"), "Explore learning resources")
        self.use(self.academy)
        self.assertContains(self.client.get("/work/?tab=review"), "Nothing is waiting for review.")

    def test_success_messages_point_to_the_next_step(self):
        self.use(self.academy)
        now = timezone.now()
        response = self.client.post(reverse("operations:action", args=["meeting", "create", 0]), {
            "token": uuid4(), "title": "Planning", "purpose": "Plan the term", "starts": (now + timedelta(days=2)).isoformat(),
            "ends": (now + timedelta(days=2, hours=1)).isoformat(), "audience": "invited", "agenda": "Dates"}, follow=True)
        meeting = m.Meeting.objects.get()
        message = str(list(response.context["messages"])[0])
        self.assertIn("Meeting saved.", message)
        self.assertIn(f'href="/action/meeting/invite/{meeting.pk}/"', message)
        self.assertEqual(with_next(self.academy, "task", "edit", "task", None, "Saved."), "Saved.")
        self.assertIn("Assign another task", with_next(self.academy, "task", "create", "task", None, "Task created."))
        # A step the record page would not offer this person is left out.
        self.assertEqual(with_next(self.member, "meeting", "create", "meeting", meeting, "Meeting saved."), "Meeting saved.")

    def test_only_ecosystem_management_edits_guidance_and_links_stay_safe(self):
        self.use(self.member)
        self.assertEqual(self.client.get(reverse("guide-manage")).status_code, 403)
        self.use(self.academy)
        self.assertEqual(self.client.get(reverse("guide-manage")).status_code, 403)
        self.use(self.manager)
        self.assertEqual(self.client.get(reverse("guide-manage")).status_code, 200)
        article = HelpArticle.objects.get(title="How do I submit my task?")
        url = reverse("guide-manage-edit", args=["articles", article.pk])
        form = {"title": article.title, "body": "Press Submit work.", "keywords": "", "pages": "", "roles": "", "faq": "on",
                "video_url": "", "link_label": "Open", "link_url": "javascript:alert(1)", "order": 10, "published": "on"}
        self.assertEqual(self.client.post(url, form).status_code, 200)
        self.assertNotEqual(HelpArticle.objects.get(pk=article.pk).link_url, "javascript:alert(1)")
        self.assertEqual(self.client.post(url, {**form, "link_url": "/work/"}).status_code, 302)
        self.assertEqual(HelpArticle.objects.get(pk=article.pk).body, "Press Submit work.")
        for bad in ("javascript:alert(1)", "//evil.example", "data:text/html,x"):
            with self.assertRaises(ValidationError):
                safe_link(bad)
        guide = PageGuide.objects.filter(next_url__gt="").first()
        guide.next_url = "javascript:alert(1)"
        with self.assertRaises(ValidationError):
            guide.full_clean()
