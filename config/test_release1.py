"""Release 1: the two-minute first step, first replies, fewer pop-ups, the shorter tour, the lighter menu, settled
applications, and the Behaviour pages that measure them. Every change is tested with its switch on and off."""
from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from config.accounts.models import Role, Scope
from config.behaviour import jobs, measures, populations as pop
from config.behaviour.features import feature, set_feature
from config.behaviour.models import Event, Finding, Report
from config.engage import responders
from config.engage.first_step import can_offer
from config.engage.models import Comment, Draft, FirstStep, Post, Responder, ResponderAway, ReplyAssignment, Visit
from config.engage.views import device_of
from config.guide.models import GuideEvent
from config.operations import models as m, policies as p
from config.operations.models import Notice
from config.people.models import AuditEvent
from config.people.models import ApplicantIntake, Capability, RegistrationApproval, WorkspaceGrant
from config.test_people import workspace


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class Release1Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from config.behaviour.features import set_feature
        # Home before Easy start's hello (its switch-off path); test_easystart covers the hello.
        set_feature("say_hello", False)
        # The plan's first win and Week 1 next step (switches first_win, week1_next) are tested in test_plan; these cover the paths before them.
        set_feature("first_win", False)
        set_feature("week1_next", False)
        cls.member = workspace("r1member", Role.MEMBER, Scope.ECOSYSTEM)
        cls.peer = workspace("r1peer", Role.MEMBER, Scope.ECOSYSTEM)
        cls.manager = workspace("r1manager", Role.MANAGEMENT, Scope.ECOSYSTEM)
        for capability in set(Capability.values) | set(p.GRANTS.values()):
            WorkspaceGrant.objects.get_or_create(workspace=cls.manager, capability=capability)
        cls.due = timezone.now() + timedelta(days=20)
        cls.task = m.Task.objects.create(scope=Scope.ECOSYSTEM, created_by=cls.manager, title="Week 1: Problem mapping", assignee=cls.member,
                                         reviewer=cls.manager, due=cls.due, status=m.Task.Status.ASSIGNED)

    def use(self, who):
        self.client.force_login(who.identity.user)

    def first(self, **data):
        return self.client.post(reverse("first-step"), {"who": "First-year students off campus", "why": "They miss lectures when the bus is late", **data})

    # ---- The two-minute first step ------------------------------------------------------------------------------------

    def test_the_card_offers_two_fields_and_a_choice_with_no_default(self):
        self.use(self.member)
        page = self.client.get(reverse("dashboard"))
        self.assertEqual(page.context["home"]["action"]["kind"], "first-share")
        html = page.content.decode()
        self.assertIn('name="who"', html)
        self.assertIn('name="why"', html)
        self.assertIn("Members and staff can read it and reply.", html)
        self.assertIn("Only you can see it, in your Week 1 draft.", html)
        self.assertNotIn('value="community" checked', html)
        self.assertNotIn('value="private" checked', html)
        self.assertNotIn("usually replies within a day", html)   # no promise without agreed cover
        self.assertTrue(Event.objects.filter(kind="first_card_shown", workspace=self.member).exists())

    def test_private_first_step_fills_part_one_and_posts_nothing(self):
        self.use(self.member)
        self.first(audience="private")
        step = FirstStep.objects.get(workspace=self.member)
        self.assertEqual((step.audience, step.post), ("private", None))
        draft = Draft.objects.get(task=self.task, author=self.member)
        self.assertEqual(draft.data["who"], "First-year students off campus")
        self.assertEqual(draft.data["why"], "They miss lectures when the bus is late")
        self.assertFalse(Post.objects.filter(author=self.member).exists())
        self.task.refresh_from_db()
        self.assertEqual(self.task.due, self.due)   # the deadline is never changed
        # The card has done its job; Home moves on to the draft.
        self.assertNotEqual(self.client.get(reverse("dashboard")).context["home"]["action"]["kind"], "first-share")

    def test_sharing_posts_once_however_often_it_is_sent(self):
        self.use(self.member)
        self.first(audience="community")
        self.first(audience="community")
        posts = Post.objects.filter(author=self.member)
        self.assertEqual(posts.count(), 1)
        self.assertIn("Who faces it: First-year students off campus", posts.get().body)
        self.assertEqual(FirstStep.objects.get(workspace=self.member).post, posts.get())

    def test_no_choice_or_empty_boxes_save_nothing(self):
        self.use(self.member)
        self.first()
        self.first(who="", audience="private")
        self.assertFalse(FirstStep.objects.exists())
        self.assertFalse(Draft.objects.exists())

    def test_existing_words_in_part_one_are_never_overwritten(self):
        Draft.objects.create(task=self.task, author=self.member, form="week1", data={"who": "My own words"}, version=3)
        self.assertIsNone(can_offer(self.member))
        self.use(self.member)
        self.first(audience="community")
        self.assertEqual(Draft.objects.get(task=self.task, author=self.member).data, {"who": "My own words"})
        self.assertFalse(FirstStep.objects.exists())
        self.assertFalse(Post.objects.exists())

    def test_a_private_first_step_can_be_shared_later_once(self):
        self.use(self.member)
        self.first(audience="private")
        self.assertContains(self.client.get(reverse("dashboard")), "Share part 1 in Community")
        self.client.post(reverse("first-step"), {"do": "share"})
        self.client.post(reverse("first-step"), {"do": "share"})
        self.assertEqual(Post.objects.filter(author=self.member).count(), 1)

    def test_switched_off_the_card_is_not_offered(self):
        set_feature("first_share", False)
        self.use(self.member)
        self.assertNotEqual(self.client.get(reverse("dashboard")).context["home"]["action"]["kind"], "first-share")

    def test_only_members_can_save_a_first_step(self):
        self.use(self.manager)
        self.assertEqual(self.first(audience="private").status_code, 403)

    # ---- First replies --------------------------------------------------------------------------------------------------

    def post(self, author, hours_ago=0, body="A question about building a drone with no budget at all"):
        row = Post.objects.create(author=author, kind=Post.Kind.QUESTION, body=body)
        Post.objects.filter(pk=row.pk).update(created=timezone.now() - timedelta(hours=hours_ago))
        row.refresh_from_db()
        return row

    def agree(self, person, kind=Responder.Kind.PRIMARY):
        return Responder.objects.create(person=person, kind=kind, starts=timezone.localdate() - timedelta(days=1), status=Responder.Status.CONFIRMED)

    def test_a_post_waits_until_someone_else_replies(self):
        post = self.post(self.member, hours_ago=2)
        self.assertEqual([i["post"] for i in responders.queue()], [post])
        Comment.objects.create(post=post, author=self.member, body="Adding more detail to my own question here")
        self.assertEqual(len(responders.queue()), 1)   # the author's own reply doesn't count
        Comment.objects.create(post=post, author=self.peer, body="Try the campus maker space first")
        self.assertEqual(responders.queue(), [])

    def test_waiting_posts_escalate_and_go_overdue(self):
        primary, backup = self.agree(self.manager).person, self.agree(self.peer, Responder.Kind.BACKUP).person
        new, late, old = self.post(self.member, 1), self.post(self.member, 13), self.post(self.member, 30)
        items = {i["post"].pk: i for i in responders.queue()}
        self.assertEqual([items[x.pk]["state"] for x in (new, late, old)], ["new", "escalated", "overdue"])
        self.assertEqual(items[new.pk]["owner"], primary)
        self.assertEqual(items[new.pk]["helpers"], [])
        self.assertEqual(items[late.pk]["helpers"], [backup])
        self.assertTrue(items[old.pk]["first"])
        self.assertFalse(items[new.pk]["first"])

    def test_a_responder_who_is_away_is_passed_over(self):
        self.agree(self.manager)
        self.agree(self.peer)
        ResponderAway.objects.create(person=self.manager, starts=timezone.localdate(), ends=timezone.localdate())
        post = self.post(self.member, 1)
        ReplyAssignment.objects.create(post=post, responder=self.manager, by=self.manager)
        item = responders.queue()[0]
        self.assertEqual(item["owner"], self.peer)
        self.assertIn("is away today", item["note"])

    def test_only_agreed_rows_cover_a_day_and_the_promise_needs_every_day(self):
        Responder.objects.create(person=self.manager, starts=timezone.localdate(), status=Responder.Status.PROPOSED)
        self.assertFalse(responders.promise_allowed())
        self.assertEqual(responders.coverage()["days"][0]["planned"], [self.manager])   # shown as planned, not as cover
        self.agree(self.manager)
        self.assertFalse(responders.promise_allowed())   # no backup yet
        self.agree(self.peer, Responder.Kind.BACKUP)
        self.assertTrue(responders.promise_allowed())

    def test_the_promise_switch_is_refused_without_cover_and_shown_only_with_it(self):
        self.use(self.manager)
        self.client.post(reverse("behaviour-switch", args=["reply_promise"]), {"on": "1"})
        self.assertFalse(feature("reply_promise"))
        self.agree(self.manager)
        self.agree(self.peer, Responder.Kind.BACKUP)
        self.client.post(reverse("behaviour-switch", args=["reply_promise"]), {"on": "1"})
        self.assertTrue(feature("reply_promise"))
        self.assertTrue(AuditEvent.objects.filter(action="behaviour_switch", current__key="reply_promise").exists())
        self.use(self.member)
        self.assertContains(self.client.get(reverse("dashboard")), "Someone usually replies within a day.")

    def test_the_reply_page_is_for_staff_and_adds_people_as_proposed(self):
        self.use(self.member)
        self.assertEqual(self.client.get(reverse("reply-queue")).status_code, 403)
        self.use(self.manager)
        for tab in ("queue", "rota", "report"):
            self.assertEqual(self.client.get(reverse("reply-queue"), {"tab": tab}).status_code, 200)
        self.client.post(reverse("reply-queue"), {"do": "add", "person": self.peer.pk, "kind": "primary", "weekdays": ["0", "1"],
                                                  "starts": timezone.localdate().isoformat()})
        row = Responder.objects.get(person=self.peer)
        self.assertEqual((row.status, row.weekdays), ("proposed", "01"))
        self.assertTrue(AuditEvent.objects.filter(action="responder_add", target=row.pk).exists())

    def test_notices_to_responders_wait_for_their_switch(self):
        self.agree(self.manager)
        self.post(self.member, 1)
        self.assertEqual(responders.notify(), 0)
        set_feature("reply_notify", True)
        self.assertEqual(responders.notify(), 1)
        self.assertEqual(responders.notify(), 0)   # once per post

    def test_reading_replies_is_recorded_once(self):
        post = self.post(self.member, 3)
        Comment.objects.create(post=post, author=self.peer, body="Here is a useful pointer for you")
        self.use(self.member)
        self.client.get(reverse("community-post", args=[post.pk]))
        self.client.get(reverse("community-post", args=[post.pk]))
        self.assertEqual(Event.objects.filter(kind="reply_seen", object_id=post.pk).count(), 1)

    # ---- Pop-ups, tour, menu -----------------------------------------------------------------------------------------------

    def test_about_pop_up_opens_once_and_says_so(self):
        self.use(self.member)
        html = self.client.get(reverse("operations:index", args=["work"])).content.decode()
        if 'data-page-guide="' in html:
            self.assertIn("Opens by itself once.", html)
            self.assertNotIn("data-page-guide-never", html)
        self.assertIn('"guide_once": true', html)
        set_feature("guide_once", False)
        html = self.client.get(reverse("operations:index", args=["work"])).content.decode()
        self.assertIn('"guide_once": false', html)

    def test_members_get_a_three_stop_tour(self):
        from config.guide.templatetags.guide import welcome_tour
        self.assertEqual([s["target"] for s in welcome_tour("member")],
                         ["[data-tour=next-step]", "[data-tour=nav-community]", "[data-tour=help]"])
        set_feature("tour_short", False)
        self.assertNotEqual(len(welcome_tour("member")), 3)

    def test_the_lighter_menu_keeps_every_page_reachable(self):
        self.use(self.member)
        html = self.client.get(reverse("dashboard")).content.decode()
        self.assertIn("<span>My program</span>", html)
        self.assertNotIn("<b>Opportunities</b>", html)
        for name in ("Home", "My work", "Community", "Projects", "Meetings", "People", "My portfolio", "Saved", "Settings"):
            self.assertIn(f"<span>{name}</span>", html)
        self.assertIn(reverse("operations:index", args=["programs"]), html)
        set_feature("menu_lite", False)
        html = self.client.get(reverse("dashboard")).content.decode()
        self.assertIn("<span>Programs</span>", html)
        self.assertIn("<b>Opportunities</b>", html)

    # ---- Approved members' unsent applications ---------------------------------------------------------------------------

    def intake(self, who, approved=True):
        row = ApplicantIntake.objects.create(email=who.identity.email, name="Applicant", identity=who.identity, draft={"personal": {}},
                                             confirmed=["personal"])
        if approved:
            RegistrationApproval.objects.create(intake=row, actor=self.manager, delivery="delivered")
        return row

    def test_an_approved_member_is_told_the_form_is_optional(self):
        from config.people.intake import application_state
        row = self.intake(self.member)
        self.assertEqual(application_state(row), "settled")
        self.use(self.member)
        page = self.client.get(reverse("intake-checklist"))
        self.assertContains(page, "already a DigiNorth member.")
        self.assertContains(page, "Optional")
        self.assertEqual(ApplicantIntake.objects.get(pk=row.pk).application, None)   # nothing closed or sent
        set_feature("app_settled", False)
        self.assertNotContains(self.client.get(reverse("intake-checklist")), "already a DigiNorth member")

    def test_someone_not_yet_approved_still_sees_their_checklist(self):
        from config.people.intake import application_state
        applicant = workspace("r1applicant", Role.MEMBER, Scope.ECOSYSTEM)
        row = self.intake(applicant, approved=False)
        self.assertEqual(application_state(row), "needed")
        self.use(applicant)
        self.assertNotContains(self.client.get(reverse("intake-checklist")), "already a DigiNorth member")

    # ---- Measurement -------------------------------------------------------------------------------------------------------

    def test_members_exclude_staff_and_test_accounts(self):
        test = workspace("r1test", Role.MEMBER, Scope.ECOSYSTEM)
        test.identity.email = "someone@m.digi02.org"
        test.identity.save()
        ids = pop.member_ids()
        self.assertIn(self.member.pk, ids)
        self.assertNotIn(test.pk, ids)
        self.assertNotIn(self.manager.pk, ids)

    def test_private_drafts_are_not_visible_contributions(self):
        start = timezone.now() - timedelta(hours=1)
        Draft.objects.create(task=self.task, author=self.member, form="week1", data={"who": "Long enough private words here"})
        self.assertEqual(pop.meaningful(start, timezone.now() + timedelta(minutes=1)), {})
        self.post(self.member)
        self.assertIn(self.member.pk, pop.meaningful(start, timezone.now() + timedelta(minutes=1)))

    def test_devices_are_read_from_the_browser_and_not_kept(self):
        self.assertEqual(device_of("Mozilla/5.0 (Linux; Android 13; SM-A135F) AppleWebKit Mobile Safari"), "phone")
        self.assertEqual(device_of("Mozilla/5.0 (iPad; CPU OS 17_0)"), "tablet")
        self.assertEqual(device_of("Mozilla/5.0 (X11; Linux x86_64) Chrome/120"), "computer")
        self.use(self.member)
        self.client.post(reverse("engage-visit"), '{"path": "/dashboard/", "page": "home"}', content_type="application/json",
                         HTTP_USER_AGENT="Mozilla/5.0 (iPhone; CPU iPhone OS 17_0) Mobile")
        self.assertEqual(Visit.objects.get().device, "phone")
        self.assertFalse(any("iPhone" in str(v) for v in Visit.objects.values().first().values()))

    def test_behaviour_pages_are_for_management_only(self):
        self.post(self.member, 30)
        self.use(self.member)
        self.assertEqual(self.client.get(reverse("behaviour")).status_code, 403)
        self.use(self.manager)
        for tab in ("overview", "release1", "community", "communication", "friction", "journeys", "register", "reports", "switches"):
            page = self.client.get(reverse("behaviour"), {"tab": tab})
            self.assertEqual(page.status_code, 200, tab)
        overview = self.client.get(reverse("behaviour")).content.decode()
        self.assertIn("waiting more than a day for a first reply", overview)
        self.assertIn("Who we count", overview)

    def test_register_entries_are_added_and_audited(self):
        self.use(self.manager)
        self.client.post(reverse("behaviour-finding-new"), {"reference": "RR-900", "kind": "discovery", "title": "Test entry",
                                                            "discovered": "2026-12-24", "observation": "Seen.", "priority": "P2", "status": "open"})
        row = Finding.objects.get(reference="RR-900")
        self.assertEqual(row.created_by, self.manager)
        self.assertTrue(AuditEvent.objects.filter(action="finding_add", target=row.pk).exists())

    def test_seed_is_report_only_until_applied_and_never_changes_entries(self):
        out = StringIO()
        call_command("seed_research_register", stdout=out)
        self.assertFalse(Finding.objects.exists())
        self.assertIn("Report only", out.getvalue())
        call_command("seed_research_register", "--apply", stdout=StringIO())
        count = Finding.objects.count()
        Finding.objects.filter(reference="RR-001").update(results="Edited by a person")
        call_command("seed_research_register", "--apply", stdout=StringIO())
        self.assertEqual(Finding.objects.count(), count)
        self.assertEqual(Finding.objects.get(reference="RR-001").results, "Edited by a person")

    def test_the_job_writes_one_daily_report_and_alerts_only_in_app(self):
        self.post(self.member, 30)
        morning = (timezone.localtime() + timedelta(days=1)).replace(hour=8, minute=0)
        jobs.run(morning, write=lambda *_: None)
        jobs.run(morning + timedelta(minutes=10), write=lambda *_: None)
        self.assertEqual(Report.objects.filter(kind="daily").count(), 1)
        notices = Notice.objects.filter(workspace=self.manager, event_key__startswith="behaviour:")
        self.assertEqual(notices.count(), 1)
        self.assertFalse(Notice.objects.filter(event_key__startswith="engage:").exists())
        early = morning.replace(hour=5) + timedelta(days=1)
        jobs.run(early, write=lambda *_: None)
        self.assertEqual(Report.objects.filter(kind="daily").count(), 1)   # nothing before 7 am

    def test_release_measures_count_the_first_step(self):
        self.use(self.member)
        self.client.get(reverse("dashboard"))
        self.first(audience="community")
        r1 = measures.release1(timezone.now() - timedelta(days=1), timezone.now() + timedelta(minutes=1))
        self.assertEqual((r1["first_step"]["saved"], r1["first_step"]["shared"], r1["first_step"]["card_shown"]), (1, 1, 1))
        self.assertEqual(r1["week1"]["started"], 1)

    def test_the_engagement_tick_runs_the_behaviour_job_and_carries_on_if_it_fails(self):
        from unittest import mock
        from config.engage import jobs as engage_jobs
        lines = []
        with mock.patch("config.behaviour.jobs.operational_alerts", side_effect=RuntimeError("boom")):
            engage_jobs.tick(write=lines.append)
        self.assertTrue(any(line.startswith("Emails sent:") for line in lines))   # the email step still ran
