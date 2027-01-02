"""Brain Break in the phone app (capability brain_break), and management accounts opening Brain Break on the website.

A build that lists brain_break in X-DN-Supports gets the library, a game's level map, a stage with the saved moves, and
save, hint, restart and complete, judged by the same engine as the website, so a game carries on from one to the other.
Builds in the stores send no such word and see nothing new. A management account opening a Brain Break link on the
website lands on the settings page instead of "Not found".
"""
from datetime import date
from unittest.mock import patch
from uuid import uuid4

from django.test import Client, TestCase, override_settings
from django.urls import reverse

from config.accounts.models import Role, Scope
from config.behaviour.features import set_feature
from config.brainbreak import catalogue
from config.brainbreak.models import Attempt, PilotCohort, Preference, StageProgress
from config.mobile import tests as mobile_tests   # not the class itself, or its tests would run twice
from config.mobile.home import route_for
from config.operations import models as om, policies as p
from config.operations.models import Notice
from config.people import models as pm
from config.test_brainbreak import solve_moves
from config.test_people import workspace

OLD_BUILD = "home_blocks, first_win, say_hello, feed_filters, post_starters, reply_starters, project_start, team_space, week1_next, first_pick"
NEW_BUILD = OLD_BUILD + ", brain_break"
ROOT = mobile_tests.ROOT


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class BrainBreakOnThePhone(TestCase):
    login = mobile_tests.Mobile.login
    api = mobile_tests.Mobile.api

    def setUp(self):
        mobile_tests.Mobile.setUp(self)
        set_feature("brain_break", True)
        self.a.defaults["HTTP_X_DN_SUPPORTS"] = NEW_BUILD

    def post(self, path, data, status=200, key=None):
        return self.api(self.a, path, data, status, key)

    def open_stage(self):
        return self.api(self.a, "brainbreak/campus/1/1")["attempt"]["revision"]

    # ---- who sees it ----------------------------------------------------------------------------------------------

    def test_a_build_in_the_stores_sees_nothing_new(self):
        self.a.defaults["HTTP_X_DN_SUPPORTS"] = OLD_BUILD
        self.assertFalse(self.api(self.a, "me")["brainBreak"])
        self.api(self.a, "brainbreak", status=404)
        self.api(self.a, "brainbreak/campus/1/1", status=404)
        self.assertFalse(any(b["kind"] == "brainBreak" for b in self.api(self.a, "home")["blocks"]))
        self.assertFalse(Attempt.objects.exists())

    def test_switched_off_a_new_build_sees_nothing(self):
        set_feature("brain_break", False)
        self.assertFalse(self.api(self.a, "me")["brainBreak"])
        self.api(self.a, "brainbreak", status=404)
        self.assertFalse(any(b["kind"] == "brainBreak" for b in self.api(self.a, "home")["blocks"]))

    def test_a_member_outside_the_pilot_cohorts_sees_nothing(self):
        program = pm.ProgramReference.objects.create(scope=Scope.ECOSYSTEM, name="General Technology Foundations")
        version = om.ProgramVersion.objects.create(program=program, number=1, active=True, objectives="Learn by building.")
        cohort = om.Cohort.objects.create(scope=Scope.ECOSYSTEM, created_by=self.staff, title="Cohort 9", version=version,
                                          starts=date(2027, 1, 9), ends=date(2027, 2, 5), capacity=25, status="active")
        PilotCohort.objects.create(cohort=cohort)
        self.assertFalse(self.api(self.a, "me")["brainBreak"])
        self.api(self.a, "brainbreak", status=404)

    # ---- library, map and stage -----------------------------------------------------------------------------------

    def test_the_library_matches_the_website(self):
        self.assertTrue(self.api(self.a, "me")["brainBreak"])
        data = self.api(self.a, "brainbreak")
        self.assertEqual([g["id"] for g in data["games"]], ["campus"])
        campus = data["games"][0]
        self.assertEqual((campus["level"], campus["stage"], campus["stars"], campus["started"]), (1, 1, 0, False))
        self.assertTrue(campus["art"].endswith("/brainbreak/art/campus-email.png"))
        self.assertEqual(data["today"]["game"], "campus")
        self.assertEqual(data["continuing"], [])     # one game: no "Continue playing" list, as on the website
        self.assertEqual(data["totals"]["stars"], 0)
        self.assertEqual([row["name"] for row in data["levels"]], [name for _n, name, _goal in catalogue.LEVELS])
        self.assertTrue(data["week1"]["route"].startswith(("draft:", "workitem:", "projects", "project:")))

    def test_the_level_map_opens_one_stage_at_a_time(self):
        data = self.api(self.a, "brainbreak/campus")
        states = [row["state"] for row in data["levels"][0]["stages"]]
        self.assertEqual(states, ["current", "locked", "locked", "locked", "locked"])
        self.assertEqual(len(data["levels"]), 5)
        self.api(self.a, "brainbreak/nosuchgame", status=404)

    def test_a_locked_stage_is_refused(self):
        response = self.api(self.a, "brainbreak/campus/1/3", status=403)
        self.assertEqual(response["error"], "Solve the stage before this one to open it.")
        self.assertFalse(Attempt.objects.exists())

    def test_a_stage_has_its_board_rules_and_next_stage(self):
        data = self.api(self.a, "brainbreak/campus/1/1?from=push")
        self.assertEqual(data["attempt"]["revision"], 1)
        self.assertEqual(data["attempt"]["moves"], [])
        self.assertIn("cells", data["stage"]["board"])
        self.assertIn("Tap a tile", data["rules"])
        self.assertEqual(data["next"]["level"], 1)
        self.assertEqual(data["next"]["stage"], 2)
        self.assertFalse(data["already"])
        attempt = Attempt.objects.get()
        self.assertEqual((attempt.source, attempt.device), ("push", "app"))
        # Opening it again carries on the same attempt.
        self.api(self.a, "brainbreak/campus/1/1")
        self.assertEqual(Attempt.objects.count(), 1)

    # ---- moves ----------------------------------------------------------------------------------------------------

    def test_save_keeps_moves_and_a_retry_is_not_counted_twice(self):
        revision = self.open_stage()
        moves = solve_moves("campus", 1, 1)[:1]
        key = uuid4()
        saved = self.post("brainbreak/campus/1/1/save", {"moves": moves, "revision": revision, "seconds": 5}, key=key)
        self.assertEqual(saved["revision"], revision + 1)
        again = self.post("brainbreak/campus/1/1/save", {"moves": moves, "revision": revision, "seconds": 5}, key=key)
        self.assertTrue(again["replayed"])
        attempt = Attempt.objects.get()
        self.assertEqual((attempt.moves, attempt.revision), (moves, revision + 1))
        # The website shows the same moves.
        web = Client()
        web.force_login(self.member.identity.user)
        page = web.get(reverse("brainbreak:play", args=["campus", 1, 1]), HTTP_X_FORWARDED_PROTO="https", secure=True)
        self.assertEqual(page.context["data"]["attempt"]["moves"], moves)

    def test_an_older_save_is_refused_with_the_newer_moves(self):
        revision = self.open_stage()
        moves = solve_moves("campus", 1, 1)
        self.post("brainbreak/campus/1/1/save", {"moves": moves[:1], "revision": revision})
        stale = self.post("brainbreak/campus/1/1/save", {"moves": moves[:2], "revision": revision}, status=409)
        self.assertTrue(stale["conflict"])
        self.assertEqual(stale["attempt"]["moves"], moves[:1])
        self.assertEqual(stale["attempt"]["revision"], revision + 1)

    def test_a_move_the_rules_refuse_is_refused(self):
        revision = self.open_stage()
        source = next(i for i, c in enumerate(catalogue.stage_of("campus", 1, 1).board["cells"]) if c.get("role") == "source")
        refused = self.post("brainbreak/campus/1/1/save", {"moves": [source], "revision": revision}, status=422)
        self.assertTrue(refused["invalid"])
        self.assertEqual(Attempt.objects.get().revision, revision)

    def test_hint_and_restart(self):
        revision = self.open_stage()
        hint = self.post("brainbreak/campus/1/1/hint", {"moves": [], "revision": revision})
        self.assertEqual(hint["hints"], 1)
        self.assertTrue(hint["hint"])
        moves = solve_moves("campus", 1, 1)[:1]
        saved = self.post("brainbreak/campus/1/1/save", {"moves": moves, "revision": hint["revision"]})
        restarted = self.post("brainbreak/campus/1/1/restart", {"moves": moves, "revision": saved["revision"]})
        self.assertEqual(Attempt.objects.get().moves, [])
        self.assertEqual(restarted["revision"], saved["revision"] + 1)

    def test_complete_judges_the_solve_and_opens_the_next_stage(self):
        revision = self.open_stage()
        moves = solve_moves("campus", 1, 1)
        early = self.post("brainbreak/campus/1/1/complete", {"moves": [], "revision": revision}, status=422)
        self.assertTrue(early["error"].startswith("Not solved yet"))
        key = uuid4()
        result = self.post("brainbreak/campus/1/1/complete", {"moves": moves, "revision": revision, "seconds": 40}, key=key)
        self.assertEqual((result["stars"], result["first"], result["added"]), (3, True, 3))
        self.assertEqual(result["next"], {"level": 1, "stage": 2})
        self.assertEqual(result["nextTitle"], catalogue.stage_of("campus", 1, 2).title)
        self.assertTrue(result["lit"])
        self.assertIsNone(result["week1"])          # the Week 1 invitation waits for its own switch, as on the website
        self.assertFalse(result["invite"])
        self.assertEqual(StageProgress.objects.get().stars, 3)
        # A lost reply: the same key gives a receipt, and asking again with a new key gives the same result, not a new solve.
        self.assertTrue(self.post("brainbreak/campus/1/1/complete", {"moves": moves, "revision": revision, "seconds": 40}, key=key)["replayed"])
        again = self.post("brainbreak/campus/1/1/complete", {"moves": moves, "revision": revision})
        self.assertEqual((again["stars"], again["first"], again["added"]), (3, False, 0))
        self.assertEqual(StageProgress.objects.get().solves, 1)
        self.assertEqual(self.api(self.a, "brainbreak/campus")["levels"][0]["stages"][1]["state"], "current")

    def test_with_suggestions_on_the_result_invites_to_week1_in_the_app(self):
        set_feature("bb_suggest", True)
        revision = self.open_stage()
        result = self.post("brainbreak/campus/1/1/complete", {"moves": solve_moves("campus", 1, 1), "revision": revision})
        self.assertTrue(result["invite"])
        self.assertEqual(result["week1"]["route"].split(":")[0], "draft")
        self.assertEqual(int(result["week1"]["route"].split(":")[1]), self.task.pk)

    # ---- settings, Home and notices -------------------------------------------------------------------------------

    def test_reminder_and_sound_settings(self):
        data = self.api(self.a, "brainbreak/preferences")
        self.assertIn("At most one Brain Break reminder a day", data["note"])
        changed = self.post("brainbreak/preferences", {"push": "no", "sound": "yes"})
        self.assertEqual((changed["push"], changed["sound"]), (False, True))
        pref = Preference.objects.get(member=self.member)
        self.assertEqual((pref.push, pref.sound), (False, True))
        self.post("brainbreak/preferences", {"email": "maybe"}, status=422)
        self.assertTrue(self.api(self.a, "brainbreak/campus/1/1")["sound"])

    def test_home_has_todays_puzzle_below_the_next_step(self):
        kinds = [b["kind"] for b in self.api(self.a, "home")["blocks"]]
        self.assertIn("brainBreak", kinds)
        self.assertEqual(kinds.index("brainBreak"), kinds.index("next") + 1 if "next" in kinds else 0)
        block = next(b for b in self.api(self.a, "home")["blocks"] if b["kind"] == "brainBreak")
        self.assertEqual(block["today"]["game"], "campus")

    def test_the_daily_reminder_opens_todays_puzzle(self):
        Notice.objects.create(workspace=self.member, module="engage", kind="reminder", target=0,
                              event_key="engage:brainbreak:2027-01-04", title="Today's Brain Break",
                              link=reverse("brainbreak:daily", args=["2027-01-04"]))
        row = next(n for n in self.api(self.a, "notices")["items"] if n["title"] == "Today's Brain Break")
        self.assertEqual(row["destination"], "brainbreak:today")
        self.a.defaults["HTTP_X_DN_SUPPORTS"] = OLD_BUILD
        row = next(n for n in self.api(self.a, "notices")["items"] if n["title"] == "Today's Brain Break")
        self.assertEqual(row["destination"], "home")

    def test_website_links_open_the_app_screens(self):
        with patch("config.mobile.brainbreak.available", return_value=True):
            self.assertEqual(route_for(reverse("brainbreak:library"), self.member), "brainbreak")
            self.assertEqual(route_for(reverse("brainbreak:daily", args=["2027-01-04"]), self.member), "brainbreak:today")
            self.assertEqual(route_for(reverse("brainbreak:game", args=["campus"]), self.member), "bbgame:campus")
            self.assertEqual(route_for(reverse("brainbreak:play", args=["campus", 2, 3]), self.member), "bbplay:campus:2-3")
        with patch("config.mobile.brainbreak.available", return_value=False):
            self.assertEqual(route_for(reverse("brainbreak:library"), self.member), "")


@override_settings(SECURE_SSL_REDIRECT=False)
class ManagementOpeningBrainBreak(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.manager = workspace("bbstaff", Role.MANAGEMENT, Scope.ECOSYSTEM)
        for capability in set(pm.Capability.values) | set(p.GRANTS.values()):
            pm.WorkspaceGrant.objects.get_or_create(workspace=cls.manager, capability=capability)
        cls.member = workspace("bbplayer", Role.MEMBER, Scope.ECOSYSTEM)

    def setUp(self):
        set_feature("brain_break", True)

    def test_links_take_management_to_the_settings_page(self):
        self.client.force_login(self.manager.identity.user)
        settings_page = reverse("brainbreak:manage")
        for url in (reverse("brainbreak:library"), reverse("brainbreak:game", args=["campus"]),
                    reverse("brainbreak:play", args=["campus", 1, 1]), reverse("brainbreak:daily", args=["2027-01-04"])):
            response = self.client.get(url)
            self.assertRedirects(response, settings_page, fetch_redirect_response=False, msg_prefix=url)
        page = self.client.get(settings_page)
        self.assertEqual(page.status_code, 200)
        self.assertIn("Brain Break is played from a member account. Switch to one to play; these are its settings.",
                      [str(m) for m in page.context["messages"]])
        self.assertFalse(Attempt.objects.exists())

    def test_members_still_play(self):
        self.client.force_login(self.member.identity.user)
        self.assertEqual(self.client.get(reverse("brainbreak:library")).status_code, 200)
        self.assertEqual(self.client.get(reverse("brainbreak:play", args=["campus", 1, 1])).status_code, 200)
