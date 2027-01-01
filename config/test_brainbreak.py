"""Brain Break: the first journey end to end, and the rules that keep it honest.

John opens the daily email, plays Light Up the Campus, starts Week 1 from the result, saves privately, resumes on
another device, submits, asks to join a matching team with a role, is accepted, answers his first team task and gets a
reply. Everything is behind switches that start off, so going live changes nothing until management turns them on.
"""
import json
import uuid
from datetime import datetime, timedelta
from unittest.mock import patch

from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from config.accounts.models import Role, Scope
from config.behaviour.features import set_feature
from config.brainbreak import catalogue, daily, engine, reminders
from config.brainbreak.models import Attempt, DailyPick, FirstTask, FirstTaskMessage, Preference, Reminder, StageProgress
from config.engage.drafts import progress
from config.engage.models import Draft, Email, JoinRequest, Opening, ProjectTodo, Unsubscribe
from config.operations import models as om, policies as p
from config.operations.models import Notice
from config.people import models as pm
from config.test_people import workspace

PROBLEM = "Students struggle to charge their phones during power cuts."
LAGOS_NOON = datetime(2027, 1, 4, 11, 0, tzinfo=daily.LAGOS)


def solve_moves(game_id, level, stage):
    """The known solution as taps, from the stage's start."""
    built = catalogue.stage_of(game_id, level, stage)
    from config.brainbreak.catalogue.campus import turns_needed
    cells = built.board["cells"]
    return [i for i, mask in built.solution["masks"].items() for _ in range(turns_needed(cells[i], cells[i].get("r", 0), mask))]


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.john = workspace("john", Role.MEMBER, Scope.ECOSYSTEM)
        cls.john.identity.user.first_name = "John"
        cls.john.identity.user.save()
        cls.lead = workspace("adalead", Role.MEMBER, Scope.ECOSYSTEM)
        cls.other = workspace("outsider", Role.MEMBER, Scope.ECOSYSTEM)
        cls.manager = workspace("bbmanager", Role.MANAGEMENT, Scope.ECOSYSTEM)
        for capability in set(pm.Capability.values) | set(p.GRANTS.values()):
            pm.WorkspaceGrant.objects.get_or_create(workspace=cls.manager, capability=capability)
        cls.task = om.Task.objects.create(scope=Scope.ECOSYSTEM, created_by=cls.manager, title="Week 1: Problem mapping",
                                          assignee=cls.john, reviewer=cls.manager, due=timezone.now() + timedelta(days=20),
                                          status=om.Task.Status.ASSIGNED)
        stage = om.ProjectStage.objects.create(scope=Scope.ECOSYSTEM, name="Idea", position=1)
        cls.solar = om.Project.objects.create(scope=Scope.ECOSYSTEM, created_by=cls.lead, title="Solar Study Hub (sample)",
                                              objectives="Solar charging points so students can charge phones during power cuts.",
                                              stage=stage, lead=cls.lead)
        Opening.objects.create(project=cls.solar, opened_by=cls.lead, looking_for="Anyone curious about solar power",
                               roles="Research\nDesign\nElectronics", capacity=6,
                               first_task="Which campus spot would you choose for a solar charging point, and why?")
        cls.rooms = om.Project.objects.create(scope=Scope.ECOSYSTEM, created_by=cls.lead, title="Room Alert (sample)",
                                              objectives="Tell students when a lecture room changes.", stage=stage, lead=cls.lead)
        Opening.objects.create(project=cls.rooms, opened_by=cls.lead, roles="Coding", first_task="List three rooms.")

    def setUp(self):
        for key in ("brain_break", "bb_suggest", "team_first"):
            set_feature(key, True)

    def use(self, who, client=None):
        (client or self.client).force_login(who.identity.user)

    def api(self, op, moves, revision, level=1, stage=1, client=None):
        url = reverse("brainbreak:api", args=["campus", level, stage, op])
        response = (client or self.client).post(url, json.dumps({"moves": moves, "revision": revision}), content_type="application/json")
        return response.status_code, response.json()

    def open_stage(self, level=1, stage=1):
        page = self.client.get(reverse("brainbreak:play", args=["campus", level, stage]))
        self.assertEqual(page.status_code, 200)
        return page.context["data"]["attempt"]["revision"]


class CatalogueTests(TestCase):
    def test_every_published_stage_passes_the_checks(self):
        self.assertEqual(catalogue.check_all(), [])
        self.assertEqual(len(catalogue.order()), 25)
        self.assertEqual([catalogue.stage_of("campus", 1, n).title for n in range(1, 6)],
                         ["First connection", "Turn the corner", "Reach the library", "Avoid the dead end", "Power the courtyard"])

    def test_each_known_solution_wins_and_the_start_never_does(self):
        module = catalogue.game("campus").module
        for level, stage in catalogue.order():
            built = catalogue.stage_of("campus", level, stage)
            defn = built.public(module.VERSION)
            self.assertFalse(module.won(defn, module.start(defn)), built.key)
            self.assertTrue(module.won(defn, catalogue.replay("campus", defn, solve_moves("campus", level, stage))), built.key)
            self.assertNotIn("solution", defn)

    def test_the_rules_refuse_what_they_should(self):
        defn = catalogue.stage_of("campus", 1, 1).public(1)
        for move, words in ((0, "empty"), (3, "fixed"), (99, "isn't a tile"), ("4", "isn't a tile")):
            with self.assertRaisesMessage(catalogue.Invalid, words):
                catalogue.replay("campus", defn, [move])


class OffByDefaultTests(Base):
    def setUp(self):
        pass  # every switch at its default

    def test_nothing_shows_and_week1_is_as_before(self):
        self.use(self.john)
        self.assertEqual(self.client.get(reverse("brainbreak:library")).status_code, 404)
        home = self.client.get(reverse("dashboard"))
        self.assertNotContains(home, "Brain Break")
        self.assertIsNone(home.context["home"]["brainbreak"])
        Draft.objects.create(task=self.task, author=self.john, form="week1", data={"who": "x", "why": "y"})
        part2 = self.client.get(reverse("work-draft", args=[self.task.pk]) + "?step=1")
        self.assertNotContains(part2, "I&#x27;m still exploring</label>")
        self.assertContains(part2, 'name="exploring"')
        self.assertEqual(reminders.send_daily(LAGOS_NOON), 0)


class JourneyTests(Base):
    def test_the_first_journey_from_email_to_first_team_task(self):
        # 1. The sample email.
        pick = daily.pick(self.john, daily.today(LAGOS_NOON))
        self.assertEqual((pick.game, pick.level, pick.stage), ("campus", 1, 1))
        subject, html, text = reminders.build_email(self.john, pick)(1)
        self.assertEqual(subject, "John, can you light up the campus?")
        for words in ("Daily Brain Break", "Rotate the tiles to bring solar power to campus.", "About 60 seconds.", "Play now",
                      "Manage email preferences", "campus-email.png"):
            self.assertIn(words, html)
        self.assertNotIn("<script", html)
        self.assertIn("Play now: ", text)
        # 2. Signed out, the link asks for sign-in and comes back to the stage.
        link = daily.link(pick, "email")
        response = self.client.get(link)
        self.assertEqual(response.status_code, 302)
        self.assertIn("next=", response["Location"])
        from config.accounts.member_links import member_destination
        self.assertEqual(member_destination(link), link)
        self.use(self.john)
        with patch("config.brainbreak.daily.today", return_value=pick.day):
            response = self.client.get(link)
        self.assertRedirects(response, reverse("brainbreak:play", args=["campus", 1, 1]) + "?from=email", fetch_redirect_response=False)
        # 3. He plays: a move the rules refuse is explained and nothing is lost; the right turn lights the library.
        page = self.client.get(response["Location"])
        self.assertContains(page, "First connection")
        self.assertContains(page, "Tap this tile to turn it a quarter turn.")
        revision = page.context["data"]["attempt"]["revision"]
        code, reply = self.api("save", [0], revision)
        self.assertEqual((code, reply["invalid"]), (422, True))
        code, reply = self.api("save", [4], revision)
        self.assertEqual(code, 200)
        # 4. The result.
        code, result = self.api("complete", [4], reply["revision"])
        self.assertEqual(code, 200)
        self.assertEqual((result["lit"], result["question"]), ("The campus is lit!", "Where do students struggle to charge their phones?"))
        self.assertEqual((result["stars"], result["first"], result["nextTitle"]), (3, True, "Turn the corner"))
        self.assertEqual(result["week1"]["state"], "start")
        self.assertTrue(result["invite"])
        # 5. Week 1 from the result, with the game's suggestions.
        start = self.client.get(result["week1"]["url"])
        self.assertRedirects(start, reverse("work-draft", args=[self.task.pk]) + "?step=0", fetch_redirect_response=False)
        part1 = self.client.get(start["Location"])
        self.assertContains(part1, f'data-text="{PROBLEM}" data-area="Power and environment"')
        self.assertFalse(Draft.objects.filter(task=self.task, author=self.john).exclude(data={}).exists())  # nothing saved yet
        draft = Draft.objects.get(task=self.task, author=self.john)
        self.save_draft(draft, 0, area="Power and environment", who=PROBLEM, why="")
        part2 = self.client.get(reverse("work-draft", args=[self.task.pk]) + "?step=1")
        self.assertContains(part2, "I want to learn how to design a solar charging point.")
        self.assertContains(part2, 'name="offer" value="I&#x27;m still exploring"')
        self.save_draft(draft, 1, learn="I want to learn how to design a small solar charging point for the hostel.",
                        offer="I'm still exploring", skill="")
        part3 = self.client.get(reverse("work-draft", args=[self.task.pk]) + "?step=2")
        self.assertContains(part3, "Ask two students where they charge their phones when the power is off.")
        self.save_draft(draft, 2, next="Ask two students where they charge their phones when the power is off.")
        draft.refresh_from_db()
        self.assertEqual(progress(draft), (3, 3))
        # ...leaves, and resumes on another device.
        phone = Client()
        self.use(self.john, phone)
        again = phone.get(reverse("work-draft-preview", args=[self.task.pk]))
        self.assertContains(again, "design a small solar charging point for the hostel")
        self.assertContains(again, "I&#x27;m still exploring")
        self.assertContains(again, "Submit Week 1")
        # 6. He submits on purpose; it reaches the reviewer.
        token = str(uuid.uuid4())
        phone.post(reverse("work-draft-preview", args=[self.task.pk]), {"token": token})
        phone.post(reverse("work-draft-preview", args=[self.task.pk]), {"token": token})   # a second tap
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, om.Task.Status.SUBMITTED)
        self.assertEqual(self.task.submissions.count(), 1)
        self.assertIn("What can you offer?\nI'm still exploring", self.task.submissions.get().notes)
        # 7. A matching team, a role, a preview, then the request.
        teams = self.client.get(reverse("brainbreak:projects") + "?game=campus")
        self.assertContains(teams, "Solar Study Hub (sample)")
        self.assertContains(teams, "like the puzzle you just solved")
        self.assertNotContains(teams, "Room Alert (sample)")
        join = reverse("brainbreak:join", args=[self.solar.pk])
        self.assertContains(self.client.get(join), "Which campus spot would you choose")
        preview = self.client.post(join, {"role": "Research", "message": "I'd like to help with the survey."})
        self.assertContains(preview, "This is what")
        self.assertFalse(JoinRequest.objects.exists())          # nothing sent until he confirms
        ask = {"op": "ask", "project": self.solar.pk, "role": "Research", "message": "I'd like to help with the survey.", "next": join}
        self.client.post(reverse("open-projects"), ask)
        self.client.post(reverse("open-projects"), ask)          # a repeated tap
        row = JoinRequest.objects.get()
        self.assertEqual((row.role, row.decided), ("Research", None))
        self.assertContains(self.client.get(join), "Your request is waiting")
        lead_notice = Notice.objects.get(workspace=self.lead, event_key=f"join-request:{row.pk}")
        self.assertEqual(lead_notice.link, reverse("project-page", args=[self.solar.pk]) + "#requests")
        self.assertIn("Role: Research.", lead_notice.body)
        self.use(self.lead)
        self.assertRedirects(self.client.post(reverse("operations:notice", args=[lead_notice.pk])), lead_notice.link, fetch_redirect_response=False)
        self.use(self.john)
        # ...someone who isn't the lead can't say yes.
        self.use(self.other)
        refused = self.client.post(reverse("open-projects"), {"op": "accept", "request": row.pk})
        self.assertEqual(refused.status_code, 403)
        # 8. The lead says yes; John gets a notice, answers his first task and gets a reply.
        self.use(self.lead)
        self.client.post(reverse("open-projects"), {"op": "accept", "request": row.pk})
        member = om.ProjectMember.objects.get(project=self.solar, participant=self.john)
        self.assertEqual(member.responsibility, "Research")
        task = FirstTask.objects.get(member=self.john)
        self.assertEqual((task.reviewer, task.todo.owner), (self.lead, self.john))
        notice = Notice.objects.get(workspace=self.john, event_key=f"project-member:{member.pk}")
        self.assertEqual(notice.link, reverse("brainbreak:team-task", args=[task.pk]))
        self.use(self.john)
        self.assertRedirects(self.client.post(reverse("operations:notice", args=[notice.pk])), notice.link, fetch_redirect_response=False)
        page = self.client.get(notice.link)
        self.assertContains(page, "Which campus spot would you choose for a solar charging point")
        self.assertContains(page, "Reviewer:")
        check = self.client.post(notice.link, {"op": "preview", "body": "The library steps: everyone waits there."})
        self.assertContains(check, "Share this with the team?")
        self.assertFalse(FirstTaskMessage.objects.exists())
        send = {"op": "send", "body": "The library steps: everyone waits there.", "token": "t1"}
        self.client.post(notice.link, send)
        self.client.post(notice.link, send)                       # a repeated tap sends once
        self.assertEqual(FirstTaskMessage.objects.count(), 1)
        self.assertIsNotNone(ProjectTodo.objects.get(pk=task.todo_id).done)
        self.use(self.lead)
        self.client.post(notice.link, {"op": "send", "body": "Great spot. Can you count how many people wait there?", "token": "t2"})
        reply = Notice.objects.filter(workspace=self.john, event_key__startswith=f"engage:first-task-reply:{task.pk}").get()
        self.assertEqual(reply.link, notice.link)
        self.assertTrue(self.client.get(notice.link).status_code == 200)
        self.use(self.other)
        self.assertEqual(self.client.get(notice.link).status_code, 403)   # not on the team

    def save_draft(self, draft, step, **values):
        draft.refresh_from_db()
        response = self.client.post(reverse("work-draft", args=[self.task.pk]),
                                    {"version": draft.version, "step": step, "go": "save", **values}, HTTP_X_DRAFT_AUTOSAVE="1")
        self.assertEqual(response.status_code, 200, response.content)
        return response


class PlayRulesTests(Base):
    def test_stars_keep_the_best_and_never_count_twice(self):
        self.use(self.john)
        revision = self.open_stage()
        code, reply = self.api("hint", [], revision)
        self.assertEqual((code, reply["hint"]["cells"]), (200, [4]))
        code, first = self.api("complete", [4], reply["revision"])
        self.assertEqual((first["stars"], first["added"]), (1, 1))          # a hint: one star
        code, again = self.api("complete", [4], reply["revision"] + 1)
        self.assertEqual((code, again["added"]), (200, 0))                  # a repeated tap answers the same
        revision = self.open_stage()
        code, better = self.api("complete", [4], revision)
        self.assertEqual((better["stars"], better["added"]), (3, 2))
        revision = self.open_stage()
        code, worse = self.api("complete", [4, 4, 4], revision)             # solved, but past the target
        self.assertEqual((worse["stars"], worse["best"], worse["added"]), (2, 3, 0))
        row = StageProgress.objects.get(member=self.john, game="campus", level=1, stage=1)
        self.assertEqual((row.stars, row.solves, row.fewest_moves), (3, 3, 1))
        self.assertEqual(engine.totals(self.john)["stars"], 3)

    def test_locked_stages_stale_saves_and_a_client_claiming_a_win(self):
        self.use(self.john)
        self.assertEqual(self.client.get(reverse("brainbreak:play", args=["campus", 1, 2])).status_code, 302)
        code, _reply = self.api("save", [], 1, stage=2)
        self.assertEqual(code, 403)
        revision = self.open_stage()
        code, _reply = self.api("save", [4, 4], revision)
        code, stale = self.api("save", [4], revision)                       # an older device
        self.assertEqual((code, stale["conflict"], stale["attempt"]["moves"]), (409, True, [4, 4]))
        code, refused = self.api("complete", [4, 4], revision + 1)          # not actually solved
        self.assertEqual(code, 422)
        self.assertIn("Not solved yet", refused["error"])
        self.assertFalse(StageProgress.objects.exists())

    def test_solving_stage_5_opens_the_next_level_and_the_last_one_masters_the_game(self):
        for level, stage in catalogue.order()[:-1]:
            StageProgress.objects.create(member=self.john, game="campus", level=level, stage=stage, version=1, stars=1,
                                         fewest_moves=1, first_solved=timezone.now(), best_at=timezone.now())
        self.assertTrue(engine.unlocked(engine.stars_of(self.john, "campus"), 2, 1))
        self.use(self.john)
        revision = self.open_stage(5, 5)
        code, result = self.api("complete", solve_moves("campus", 5, 5), revision, level=5, stage=5)
        self.assertEqual((code, result["mastered"], result["next"]), (200, True, None))
        daily_pick = daily.choose(self.john, catalogue.game("campus"))
        self.assertTrue(daily_pick[2])                                      # a replay challenge now

    def test_the_level_map_and_library(self):
        self.use(self.john)
        page = self.client.get(reverse("brainbreak:game", args=["campus"]))
        self.assertContains(page, "Level 1 · Explorer")
        self.assertContains(page, "Stage 2, Turn the corner: locked. Solve the stage before it to open it")
        library = self.client.get(reverse("brainbreak:library"))
        self.assertContains(library, "Today's game")
        self.assertContains(library, "You don't need to play to do Week 1 or join a team.")
        self.assertContains(library, "Write one sentence about a problem you&#x27;ve noticed.")
        home = self.client.get(reverse("dashboard"))
        self.assertContains(home, "Daily Brain Break")
        self.assertContains(home, 'href="/dashboard/brain-break/"')


class DailyAndReminderTests(Base):
    def test_one_reminder_a_day_never_twice_never_after_playing_never_when_opted_out(self):
        set_feature("bb_remind", True)
        self.assertEqual(reminders.send_daily(LAGOS_NOON - timedelta(hours=5)), 0)     # 06:00: too early
        sent = reminders.send_daily(LAGOS_NOON)
        self.assertEqual(reminders.send_daily(LAGOS_NOON + timedelta(minutes=10)), 0)  # the job runs again
        self.assertEqual(Email.objects.filter(kind="brainbreak").count(), sent)
        self.assertTrue(Email.objects.filter(kind="brainbreak", workspace=self.john, subject="John, can you light up the campus?").exists())
        self.assertEqual(Reminder.objects.filter(member=self.john).count(), 1)
        # Tomorrow: opted out, nothing.
        Unsubscribe.objects.create(workspace=self.john, kind="brainbreak")
        Preference.objects.create(member=self.john, push=False)
        reminders.send_daily(LAGOS_NOON + timedelta(days=1))
        self.assertEqual(Reminder.objects.filter(member=self.john).count(), 1)

    def test_no_reminder_once_the_daily_stage_is_solved(self):
        set_feature("bb_remind", True)
        row = daily.pick(self.john, daily.today(LAGOS_NOON))
        Attempt.objects.create(member=self.john, game="campus", level=1, stage=1, version=1, finished=LAGOS_NOON - timedelta(hours=1), stars=3)
        self.assertTrue(daily.done(self.john, row))
        reminders.send_daily(LAGOS_NOON)
        self.assertFalse(Reminder.objects.filter(member=self.john).exists())

    def test_the_pick_is_fixed_for_the_day_and_an_old_link_still_works(self):
        day = daily.today(LAGOS_NOON)
        first = daily.pick(self.john, day)
        self.assertEqual(daily.pick(self.john, day).pk, first.pk)
        self.assertEqual(DailyPick.objects.filter(member=self.john).count(), 1)
        self.assertEqual(daily.featured(day).id, "campus")
        self.use(self.john)
        with patch("config.brainbreak.daily.today", return_value=day + timedelta(days=3)):
            response = self.client.get(reverse("brainbreak:daily", args=[day.isoformat()]))
        self.assertRedirects(response, reverse("brainbreak:play", args=["campus", 1, 1]) + "?from=daily", fetch_redirect_response=False)


class SwitchOffTests(Base):
    def test_turning_it_off_hides_it_keeps_progress_and_the_rest_still_works(self):
        self.use(self.john)
        revision = self.open_stage()
        self.api("complete", [4], revision)
        set_feature("brain_break", False)
        self.assertEqual(self.client.get(reverse("brainbreak:library")).status_code, 404)
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 200)
        self.assertEqual(self.client.get(reverse("work-draft", args=[self.task.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("open-projects")).status_code, 200)
        self.assertTrue(StageProgress.objects.filter(member=self.john).exists())

    def test_a_member_can_do_week1_and_join_without_playing(self):
        self.use(self.john)
        self.assertEqual(self.client.get(reverse("work-draft", args=[self.task.pk])).status_code, 200)
        self.client.post(reverse("open-projects"), {"op": "ask", "project": self.rooms.pk, "message": "Hi"})
        self.assertTrue(JoinRequest.objects.filter(member=self.john, project=self.rooms, role="").exists())


class ManagementTests(Base):
    def test_only_management_can_open_the_settings_and_each_change_is_recorded(self):
        from config.people.models import AuditEvent
        self.use(self.john)
        self.assertEqual(self.client.get(reverse("brainbreak:manage")).status_code, 403)
        self.use(self.manager)
        page = self.client.get(reverse("brainbreak:manage"))
        self.assertContains(page, "Who sees Brain Break")
        self.assertNotContains(page, "Staging outbox")                   # tests run with debug off: never on the live site
        tomorrow = daily.today() + timedelta(days=1)
        self.client.post(reverse("brainbreak:manage"), {"op": "featured", "day": tomorrow.isoformat(), "game": "campus"})
        self.assertEqual(daily.featured(tomorrow).id, "campus")
        self.client.post(reverse("brainbreak:manage"), {"op": "match-add", "game": "campus", "project": self.rooms.pk})
        self.assertTrue(AuditEvent.objects.filter(action="brainbreak_match", target=self.rooms.pk).exists())
        self.assertTrue(AuditEvent.objects.filter(action="brainbreak_featured").exists())

    def test_a_pilot_cohort_limits_who_plays(self):
        from datetime import date
        from config.people.models import Membership
        self.assertTrue(engine.can_play(self.john))
        program = pm.ProgramReference.objects.create(scope=Scope.ECOSYSTEM, name="General Technology Foundations")
        version = om.ProgramVersion.objects.create(program=program, number=1, active=True, objectives="Learn by building.")
        cohort = om.Cohort.objects.create(scope=Scope.ECOSYSTEM, created_by=self.manager, title="Pilot cohort", version=version,
                                          starts=date(2027, 1, 9), ends=date(2027, 2, 5), capacity=25, status="active")
        self.use(self.manager)
        self.client.post(reverse("brainbreak:manage"), {"op": "pilot-add", "cohort": cohort.pk})
        self.assertFalse(engine.can_play(self.john))
        self.use(self.john)
        self.assertEqual(self.client.get(reverse("brainbreak:library")).status_code, 404)
        om.Enrollment.objects.create(cohort=cohort, member=Membership.objects.get(identity=self.john.identity, scope=Scope.ECOSYSTEM))
        self.assertTrue(engine.can_play(self.john))

    def test_a_retired_stage_is_stepped_over_and_stars_are_kept(self):
        self.use(self.john)
        revision = self.open_stage()
        self.api("complete", [4], revision)
        self.use(self.manager)
        self.client.post(reverse("brainbreak:manage"), {"op": "retire", "game": "campus", "level": 1, "stage": 2, "note": "Too hard"})
        self.use(self.john)
        self.assertEqual(self.client.get(reverse("brainbreak:play", args=["campus", 1, 2])).status_code, 302)
        self.assertEqual(self.client.get(reverse("brainbreak:play", args=["campus", 1, 3])).status_code, 200)   # opens without 1-2
        page = self.client.get(reverse("brainbreak:game", args=["campus"]))
        self.assertEqual(page.context["map"]["game"]["stage"], 3)
        self.assertEqual(engine.totals(self.john)["stars"], 3)
        self.use(self.manager)
        self.client.post(reverse("brainbreak:manage"), {"op": "restore", "game": "campus", "level": 1, "stage": 2})
        self.assertFalse(engine.retired())

    def test_the_figures_count_members_without_names(self):
        self.use(self.john)
        revision = self.open_stage()
        self.api("complete", [4], revision)
        self.use(self.manager)
        page = self.client.get(reverse("behaviour") + "?tab=brainbreak")
        self.assertEqual(page.status_code, 200)
        self.assertEqual((page.context["bb"]["players"], page.context["bb"]["solved"]), (1, 1))
        self.assertNotContains(page, "John Fixture")

    def test_game_ids_never_take_a_page_address(self):
        self.assertFalse({game.id for game in catalogue.GAMES} & catalogue.RESERVED)

    @override_settings(DEBUG=True, RESEND_API_KEY="")
    def test_the_staging_outbox_shows_what_would_have_gone_and_sends_nothing(self):
        set_feature("bb_remind", True)
        self.use(self.manager)
        with patch.multiple(reminders, SEND_FROM=0, SEND_UNTIL=24):
            done = self.client.post(reverse("brainbreak:manage"), {"op": "outbox-run"}, follow=True)
        self.assertContains(done, "written to the outbox. Nothing was delivered.")
        row = Email.objects.get(kind="brainbreak", workspace=self.john)
        self.assertEqual(row.status, Email.Status.PENDING)
        page = self.client.get(reverse("brainbreak:manage") + f"?email={row.pk}")
        self.assertContains(page, "Staging outbox")
        self.assertContains(page, "Subject: <b>John, can you light up the campus?</b>")
