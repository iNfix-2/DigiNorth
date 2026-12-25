"""Release 2, Learn with a mentor: plans, approved steps only, mentor invitations and matches, the shared space, help
questions, staff pages and the switch. Nothing here may send an email or show a draft step to a member."""
import json
import tempfile
from datetime import timedelta
from io import StringIO

from django.core import mail
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from config.accounts.models import Role, Scope
from config.behaviour.features import set_feature
from config.engage.models import Contribution, Email, Post
from config.learning import services as s
from config.learning.models import (HelpQuestion, LearningPlan, LearningStep, Mentorship, MentorshipEntry, MentorProfile,
                                    MentorshipRequest, StepProgress)
from config.operations import models as m
from config.operations.models import Notice
from config.people.models import Membership, PortalApplication, PortalCommitment, PortalSkills, ProgramReference
from config.test_people import workspace


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class LearningTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.learner = workspace("lrnlearner", Role.MEMBER, Scope.ECOSYSTEM)
        cls.mentor = workspace("lrnmentor", Role.MEMBER, Scope.ECOSYSTEM)
        cls.other = workspace("lrnother", Role.MEMBER, Scope.ECOSYSTEM)
        cls.manager = workspace("lrnmanager", Role.MANAGEMENT, Scope.ECOSYSTEM)
        program = ProgramReference.objects.create(scope=Scope.ECOSYSTEM, name="General Technology Foundations")
        version = m.ProgramVersion.objects.create(program=program, number=1, active=True, objectives="Learn by building.")
        cls.web = m.Track.objects.create(version=version, name="Software, Web and Mobile Development")
        cls.hardware = m.Track.objects.create(version=version, name="Hardware, Robotics and Embedded Systems")
        cls.step1 = LearningStep.objects.create(track=cls.web, position=1, title="Make your first web page", why="Build a page.",
                                                resource="MDN", url="https://developer.mozilla.org/", status="approved")
        cls.step2 = LearningStep.objects.create(track=cls.web, position=2, title="Style it", why="Use CSS.", resource="MDN",
                                                url="https://developer.mozilla.org/css", status="approved")
        cls.draft = LearningStep.objects.create(track=cls.web, position=3, title="Secret draft step", why="Not ready.",
                                                resource="Somewhere", url="https://example.org/", status="draft")
        for who in (cls.learner, cls.mentor, cls.other):
            Membership.objects.get_or_create(identity=who.identity, scope=Scope.ECOSYSTEM, defaults={"status": "active"})

    def use(self, who):
        self.client.force_login(who.identity.user)

    def application(self, who, **extra):
        membership = Membership.objects.filter(identity=who.identity).first()
        row = PortalApplication.objects.create(member=membership, interests=extra.pop("interests", ["Skills development"]),
                                               full_name=who.identity.user.get_full_name(), email=who.identity.email,
                                               phone="+2348000000000", field="Computer science")
        PortalSkills.objects.create(application=row, topics=extra.get("topics", ["Web development"]), level=extra.get("level", "Complete beginner"),
                                    six_months="Publish my first website")
        PortalCommitment.objects.create(application=row, hours=7, participation=extra.get("participation", {}))
        return row

    def active_mentor(self, who=None, tracks=None, capacity=2):
        who = who or self.mentor
        profile = s.answer_invite(who, True, tracks=tracks or [self.web], capacity=capacity, about="Third-year computer science")
        return profile

    def matched(self):
        self.active_mentor()
        request = s.ask_for_mentor(self.learner, goal="Help me build my first website", track=self.web)
        match = s.propose(self.manager, request, self.mentor)
        s.answer_match(self.mentor, match, True)
        match.refresh_from_db()
        return match

    def tearDown(self):
        # Learning never emails by itself: notices only, which the alert job may pick up later.
        self.assertEqual(Email.objects.count(), 0)
        self.assertEqual(len(mail.outbox), 0)

    # ---- Menus and the switch -----------------------------------------------------------------------------------------

    def test_members_see_learn_in_the_menu_and_on_phones(self):
        self.use(self.learner)
        page = self.client.get(reverse("dashboard"))
        html = page.content.decode()
        self.assertIn(f'href="{reverse("learn")}"', html)
        bottom = html[html.index('class="m-bottom"'):]
        self.assertIn(">Learn<", bottom[:bottom.index("</nav>")])
        self.assertIn("Learn with DigiNorth", html)           # the Home card
        self.assertIn("Start learning", html)

    def test_switching_learning_off_hides_the_menu_and_card_but_not_open_spaces(self):
        match = self.matched()
        set_feature("learning", False)
        self.use(self.learner)
        html = self.client.get(reverse("dashboard")).content.decode()
        self.assertNotIn(f'href="{reverse("learn")}"', html)
        self.assertNotIn("Keep learning", html)
        bottom = html[html.index('class="m-bottom"'):]
        self.assertIn(">Projects<", bottom[:bottom.index("</nav>")])
        self.assertEqual(self.client.get(reverse("learn-mentorship", args=[match.pk])).status_code, 200)

    def test_staff_get_learning_and_members_are_refused_it(self):
        self.use(self.manager)
        html = self.client.get(reverse("dashboard")).content.decode()
        self.assertIn(f'href="{reverse("learning-staff")}"', html)
        self.assertRedirects(self.client.get(reverse("learn")), reverse("learning-staff"))
        self.use(self.learner)
        self.assertEqual(self.client.get(reverse("learning-staff")).status_code, 403)
        self.assertEqual(self.client.get(reverse("learning-step-new")).status_code, 403)

    # ---- The path ----------------------------------------------------------------------------------------------------

    def test_a_draft_step_never_reaches_members_until_approved(self):
        self.use(self.learner)
        s.save_plan(self.learner, self.web, "beginner")
        html = self.client.get(reverse("learn")).content.decode()
        self.assertIn("Make your first web page", html)
        self.assertNotIn("Secret draft step", html)
        self.assertEqual(self.client.get(reverse("learn-step", args=[self.draft.pk])).status_code, 404)
        self.use(self.manager)
        self.client.post(reverse("learning-staff"), {"op": "approve", "step": self.draft.pk, "show": "paths"})
        self.draft.refresh_from_db()
        self.assertEqual(self.draft.approved_by, self.manager)
        self.use(self.learner)
        self.assertIn("Secret draft step", self.client.get(reverse("learn")).content.decode())

    def test_retired_steps_disappear_but_progress_is_kept(self):
        s.finish_step(self.learner, self.step1, "Made it")
        self.use(self.manager)
        self.client.post(reverse("learning-staff"), {"op": "retire", "step": self.step1.pk, "show": "paths"})
        self.assertTrue(StepProgress.objects.filter(member=self.learner, step=self.step1).exists())
        self.assertEqual([step.pk for step in s.path(self.web)], [self.step2.pk])

    def test_the_plan_is_suggested_from_the_application_and_saved_only_by_the_member(self):
        self.application(self.learner, topics=["Web development"], level="Beginner with exposure")
        self.use(self.learner)
        page = self.client.get(reverse("learn-plan"))
        self.assertEqual(page.context["chosen"]["track"], self.web.pk)
        self.assertEqual(page.context["chosen"]["level"], "exposure")
        self.assertEqual(page.context["chosen"]["goal"], "Publish my first website")
        self.assertEqual(page.context["chosen"]["hours"], 7)
        self.assertIn("We filled this in from your application", page.content.decode())
        self.assertFalse(LearningPlan.objects.exists())
        self.client.post(reverse("learn-plan"), {"track": self.web.pk, "level": "exposure", "goal": "A site", "hours": "7"})
        plan = LearningPlan.objects.get(member=self.learner)
        self.assertEqual((plan.track, plan.level, plan.hours), (self.web, "exposure", 7))

    def test_finishing_a_step_counts_once_and_knowing_it_counts_as_nothing(self):
        self.use(self.learner)
        s.save_plan(self.learner, self.web, "beginner")
        self.client.post(reverse("learn-step", args=[self.step1.pk]), {"op": "done", "note": "Made a page"})
        self.client.post(reverse("learn-step", args=[self.step1.pk]), {"op": "done", "note": "Again"})
        self.assertEqual(StepProgress.objects.filter(member=self.learner).count(), 1)
        self.client.post(reverse("learn-step", args=[self.step2.pk]), {"op": "knew"})
        self.assertEqual(Contribution.objects.filter(workspace=self.learner, kind="learn").count(), 1)
        self.assertEqual(s.state(self.learner)["percent"], 100)

    # ---- Mentors -----------------------------------------------------------------------------------------------------

    def test_people_who_offered_are_candidates_but_not_mentors_until_they_say_yes(self):
        self.application(self.mentor, participation={"Mentor others": "Robotics and Arduino"})
        self.application(self.other)
        candidates = s.candidates()
        self.assertEqual([row["workspace"] for row in candidates], [self.mentor])
        self.assertEqual(candidates[0]["offer"], "Robotics and Arduino")
        self.use(self.manager)
        self.client.post(reverse("learning-staff"), {"op": "invite", "member": self.mentor.pk, "show": "mentors"})
        profile = MentorProfile.objects.get(member=self.mentor)
        self.assertEqual((profile.status, profile.offer), ("invited", "Robotics and Arduino"))
        notice = Notice.objects.get(workspace=self.mentor)
        self.assertTrue(notice.event_key.startswith("engage:learn:invite:"))
        request = s.ask_for_mentor(self.learner, goal="Help me with robots please", track=self.hardware)
        self.assertNotIn(self.mentor, [row["workspace"] for row in s.suggestions(request)])
        self.use(self.mentor)
        self.assertIn("Robotics and Arduino", self.client.get(reverse("learn-mentor")).content.decode())
        self.client.post(reverse("learn-mentor"), {"op": "yes", "tracks": [self.hardware.pk], "capacity": "1"})
        self.assertIn(self.mentor, [row["workspace"] for row in s.suggestions(request)])

    def test_someone_who_said_no_is_not_asked_again_by_the_button(self):
        s.invite(self.manager, self.mentor)
        self.use(self.mentor)
        self.client.post(reverse("learn-mentor"), {"op": "no"})
        self.assertEqual(MentorProfile.objects.get(member=self.mentor).status, "declined")
        with self.assertRaises(s.Refused):
            s.invite(self.manager, self.mentor)

    def test_a_full_mentor_is_not_suggested_or_proposed(self):
        self.active_mentor(capacity=1)
        first = s.ask_for_mentor(self.other, goal="Help me build my first website", track=self.web)
        s.propose(self.manager, first, self.mentor)
        request = s.ask_for_mentor(self.learner, goal="Help me build my first website", track=self.web)
        self.assertNotIn(self.mentor, [row["workspace"] for row in s.suggestions(request)])
        with self.assertRaises(s.Refused):
            s.propose(self.manager, request, self.mentor)

    # ---- Requests and matches ----------------------------------------------------------------------------------------

    def test_asking_for_a_mentor_tells_staff_once_and_can_be_withdrawn(self):
        self.use(self.learner)
        self.client.post(reverse("learn-ask"), {"goal": "Help me build my first website", "track": self.web.pk, "help": ["Review my work", "Nonsense"]})
        request = MentorshipRequest.objects.get(learner=self.learner)
        self.assertEqual(request.help, ["Review my work"])
        self.assertTrue(Notice.objects.filter(workspace=self.manager, event_key=f"engage:learn:request:{request.pk}").exists())
        self.client.post(reverse("learn-ask"), {"goal": "Another request please", "track": self.web.pk})
        self.assertEqual(MentorshipRequest.objects.filter(learner=self.learner).count(), 1)
        self.client.post(reverse("learn-ask"), {"op": "withdraw", "request": request.pk})
        request.refresh_from_db()
        self.assertEqual(request.status, "withdrawn")

    def test_a_match_waits_for_the_mentor_and_the_learner_never_sees_who_was_asked(self):
        self.active_mentor()
        request = s.ask_for_mentor(self.learner, goal="Help me build my first website", track=self.web)
        self.use(self.manager)
        self.client.post(reverse("learning-staff"), {"op": "propose", "request": request.pk, "mentor": self.mentor.pk, "note": "You both like web"})
        match = Mentorship.objects.get(request=request)
        self.assertEqual(match.status, "proposed")
        self.assertTrue(Notice.objects.filter(workspace=self.mentor, event_key=f"engage:learn:match:{match.pk}").exists())
        self.use(self.learner)
        self.assertRedirects(self.client.get(reverse("learn-mentorship", args=[match.pk])), reverse("learn"))
        home = self.client.get(reverse("learn")).content.decode()
        self.assertNotIn(self.mentor.identity.user.get_full_name(), home)
        self.assertIn("asked them", home)
        self.use(self.mentor)
        self.assertIn("You both like web", self.client.get(reverse("learn-mentorship", args=[match.pk])).content.decode())
        self.client.post(reverse("learn-mentorship", args=[match.pk]), {"op": "accept"})
        match.refresh_from_db()
        request.refresh_from_db()
        self.assertEqual((match.status, request.status), ("active", "matched"))
        self.assertTrue(Notice.objects.filter(workspace=self.learner, event_key=f"engage:learn:matched:{match.pk}").exists())
        self.assertEqual(match.entries.filter(kind="system").count(), 1)

    def test_a_mentor_saying_no_tells_staff_and_the_request_waits_again(self):
        self.active_mentor()
        request = s.ask_for_mentor(self.learner, goal="Help me build my first website", track=self.web)
        match = s.propose(self.manager, request, self.mentor)
        self.use(self.mentor)
        self.client.post(reverse("learn-mentorship", args=[match.pk]), {"op": "decline", "reason": "Exams this month"})
        match.refresh_from_db()
        request.refresh_from_db()
        self.assertEqual((match.status, request.status), ("declined", "waiting"))
        self.assertTrue(Notice.objects.filter(workspace=self.manager, event_key=f"engage:learn:declined:{match.pk}").exists())
        self.assertFalse(Notice.objects.filter(workspace=self.learner).exists())
        self.use(self.manager)
        self.assertIn("Exams this month", self.client.get(reverse("learning-staff")).content.decode())

    def test_staff_can_take_a_request_themselves(self):
        request = s.ask_for_mentor(self.learner, goal="Help me build my first website", track=self.web)
        match = s.propose(self.manager, request, self.manager)
        self.assertEqual(match.status, "active")
        self.use(self.manager)
        page = self.client.get(reverse("learn-mentorship", args=[match.pk]))
        self.assertTrue(page.context["can_write"])

    # ---- The shared space --------------------------------------------------------------------------------------------

    def test_only_the_pair_write_staff_can_read_and_others_get_nothing(self):
        match = self.matched()
        self.use(self.learner)
        self.client.post(reverse("learn-mentorship", args=[match.pk]), {"op": "write", "kind": "question", "body": "What should I learn first?"})
        entry = MentorshipEntry.objects.get(author=self.learner)
        self.assertEqual(entry.kind, "question")
        self.assertTrue(Notice.objects.filter(workspace=self.mentor, event_key=f"engage:learn:entry:{entry.pk}").exists())
        html = self.client.get(reverse("learn-mentorship", args=[match.pk])).content.decode()
        self.assertIn("The DigiNorth team can read it if there's a concern", html)
        self.assertNotIn("+2348000000000", html)
        self.use(self.other)
        self.assertEqual(self.client.get(reverse("learn-mentorship", args=[match.pk])).status_code, 404)
        self.use(self.manager)
        page = self.client.get(reverse("learn-mentorship", args=[match.pk]))
        self.assertEqual(page.status_code, 200)
        self.assertFalse(page.context["can_write"])
        self.assertIn("What should I learn first?", page.content.decode())
        self.client.post(reverse("learn-mentorship", args=[match.pk]), {"op": "write", "body": "Staff butting in"})
        self.assertFalse(MentorshipEntry.objects.filter(author=self.manager).exists())

    def test_a_finished_step_becomes_a_check_in_only_when_shared(self):
        match = self.matched()
        self.use(self.learner)
        self.client.post(reverse("learn-step", args=[self.step1.pk]), {"op": "done", "note": "Made a page", "share": "1"})
        self.client.post(reverse("learn-step", args=[self.step2.pk]), {"op": "done", "note": "Private note"})
        entries = list(match.entries.filter(kind="checkin").values_list("body", flat=True))
        self.assertEqual(len(entries), 1)
        self.assertIn("Made a page", entries[0])
        self.assertFalse(MentorshipEntry.objects.filter(body__contains="Private note").exists())

    def test_a_meeting_time_is_saved_for_both_and_ending_stops_writing(self):
        match = self.matched()
        self.use(self.mentor)
        day = (timezone.localdate() + timedelta(days=3)).isoformat()
        self.client.post(reverse("learn-mentorship", args=[match.pk]), {"op": "meeting", "day": day, "hour": "18:30", "where": "Google Meet"})
        match.refresh_from_db()
        self.assertEqual(timezone.localtime(match.next_meeting).strftime("%H:%M"), "18:30")
        self.use(self.learner)
        self.assertIn("Google Meet", self.client.get(reverse("learn")).content.decode())
        self.client.post(reverse("learn-mentorship", args=[match.pk]), {"op": "end", "reason": "We reached the goal"})
        match.refresh_from_db()
        self.assertEqual(match.status, "ended")
        self.assertTrue(Notice.objects.filter(workspace=self.mentor, event_key=f"engage:learn:ended:{match.pk}").exists())
        with self.assertRaises(s.Refused):
            s.add_entry(self.learner, match, "note", "Hello?")
        # Once it has ended, the learner can ask again.
        s.ask_for_mentor(self.learner, goal="Help me with the next stage", track=self.web)

    # ---- Help questions ----------------------------------------------------------------------------------------------

    def test_a_help_question_goes_to_community_and_tells_mentors_on_that_track_only(self):
        self.active_mentor(tracks=[self.web])
        hardware = self.active_mentor(who=self.other, tracks=[self.hardware])
        s.save_plan(self.learner, self.web, "beginner")
        self.use(self.learner)
        self.client.post(reverse("learn-step", args=[self.step1.pk]), {"op": "help", "question": "My page shows blank, why?"})
        post = Post.objects.get(author=self.learner)
        self.assertEqual(post.kind, "question")
        self.assertIn("(While learning: Make your first web page)", post.body)
        question = HelpQuestion.objects.get(post=post)
        self.assertEqual((question.track, question.told), (self.web, 1))
        self.assertTrue(Notice.objects.filter(workspace=self.mentor, event_key=f"engage:learn:help:{post.pk}").exists())
        self.assertFalse(Notice.objects.filter(workspace=hardware.member).exists())

    # ---- Pages render in every state --------------------------------------------------------------------------------

    def test_every_member_page_opens(self):
        self.application(self.learner)
        self.use(self.learner)
        for name in ("learn", "learn-plan", "learn-ask", "learn-help"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        self.assertEqual(self.client.get(reverse("learn-step", args=[self.step1.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("learn-mentor")).status_code, 404)    # not invited
        match = self.matched()
        for who in (self.learner, self.mentor):
            self.use(who)
            for name in ("learn", "learn-help", "dashboard"):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
            self.assertEqual(self.client.get(reverse("learn-mentorship", args=[match.pk])).status_code, 200)
        self.use(self.mentor)
        self.assertEqual(self.client.get(reverse("learn-mentor")).status_code, 200)

    def test_every_staff_tab_opens(self):
        self.matched()
        s.ask_for_mentor(self.other, goal="Help me with robots please", track=self.hardware)
        self.application(self.other, participation={"Mentor others": "Arduino"})
        self.use(self.manager)
        for show in ("requests", "mentorships", "mentors", "paths", "questions"):
            self.assertEqual(self.client.get(reverse("learning-staff"), {"show": show}).status_code, 200, show)
        self.assertEqual(self.client.get(reverse("learning-step-edit", args=[self.step1.pk])).status_code, 200)

    def test_staff_add_a_step_as_a_draft(self):
        self.use(self.manager)
        self.client.post(reverse("learning-step-new"), {"track": self.hardware.pk, "title": "Blink an LED", "url": "https://wokwi.com/",
                                                         "why": "Your first program", "minutes": "20"})
        step = LearningStep.objects.get(title="Blink an LED")
        self.assertEqual((step.status, step.position, step.created_by), ("draft", 1, self.manager))
        self.client.post(reverse("learning-step-new"), {"track": self.hardware.pk, "title": "Bad link", "url": "http://insecure.example"})
        self.assertFalse(LearningStep.objects.filter(title="Bad link").exists())

    # ---- Loading the drafted starter paths ---------------------------------------------------------------------------

    def test_the_loader_reports_first_saves_drafts_and_never_duplicates(self):
        data = {"tracks": {self.hardware.name: [{"title": "Blink", "why": "First program", "resource": "Wokwi", "url": "https://wokwi.com/", "minutes": 30}]}}
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
            json.dump(data, handle)
        out = StringIO()
        call_command("load_learning_steps", handle.name, stdout=out)
        self.assertIn("Nothing saved", out.getvalue())
        self.assertFalse(LearningStep.objects.filter(title="Blink").exists())
        call_command("load_learning_steps", handle.name, "--save", stdout=StringIO())
        call_command("load_learning_steps", handle.name, "--save", stdout=StringIO())
        rows = LearningStep.objects.filter(title="Blink")
        self.assertEqual(rows.count(), 1)
        self.assertEqual((rows[0].status, rows[0].source), ("draft", "starter"))

    def test_the_starter_file_matches_the_live_track_names(self):
        import pathlib
        found = pathlib.Path(__file__).resolve().parents[2] / "staging" / "starter_paths.json"
        if not found.exists():
            found = pathlib.Path(__file__).resolve().parents[1] / "releases" / "2026-12-25-learning" / "staging" / "starter_paths.json"
        if not found.exists():
            self.skipTest("starter file lives in the release package")
        data = json.loads(found.read_text())
        live = {"Artificial Intelligence and Data Science", "Cloud Computing", "Cybersecurity and Digital Safety",
                "Hardware, Robotics and Embedded Systems", "Product Design and Digital Media", "Software, Web and Mobile Development"}
        self.assertEqual(set(data["tracks"]), live)
        for steps in data["tracks"].values():
            for row in steps:
                self.assertTrue(row["url"].startswith("https://"))
                self.assertLessEqual(len(row["title"]), 160)
                self.assertLessEqual(len(row["why"]), 600)
