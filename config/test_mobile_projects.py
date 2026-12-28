"""Web parity for the phone app, stage 4: Projects the website's way (app capabilities project_start and team_space).

Builds already in the stores send no X-DN-Supports header: their project list stays as it was, and the new routes
refuse them.
"""
from django.test import TestCase, override_settings
from django.utils import timezone

from config.behaviour.features import set_feature
from config.behaviour.models import Event
from config.engage import teams
from config.engage.projects import name_of
from config.engage.models import Dismissal, JoinRequest, Opening, ProjectTodo
from config.mobile import tests as mobile_tests   # not the class itself, or its tests would run twice
from config.operations import models as m

NEW_BUILD = "home_blocks, first_win, say_hello, feed_filters, post_starters, reply_starters, project_start, team_space"
START = {"title": "Smart irrigation", "about": "Farmers water by guess. We want a cheap soil sensor.",
         "roles": ["Electronics", "Coding"], "looking_for": "Someone who has used Arduino", "link": "github.com/example/irrigation"}


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class AppProjects(TestCase):
    login = mobile_tests.Mobile.login
    api = mobile_tests.Mobile.api

    def setUp(self):
        mobile_tests.Mobile.setUp(self)
        m.ProjectStage.objects.create(scope=self.scope, name="Idea", position=1)
        m.ProjectStage.objects.create(scope=self.scope, name="Building", position=2)
        for client in (self.a, self.b, self.c):
            client.defaults["HTTP_X_DN_SUPPORTS"] = NEW_BUILD

    def old_build(self, client):
        client.defaults.pop("HTTP_X_DN_SUPPORTS", None)
        return client

    def listed(self, **extra):
        """A project the team leads, listed in Projects and looking for people."""
        project = m.Project.objects.create(scope=self.scope, title="Bus tracker", objectives="Students wait for buses. We map them.",
                                           stage=m.ProjectStage.objects.get(name="Idea"), lead=self.lead, created_by=self.staff)
        Opening.objects.create(project=project, opened_by=self.lead, roles="Coding\nDesign", looking_for="Someone who can code",
                               first_task="Map one bus stop near you", **extra)
        return project

    # ---- Builds in the stores ----------------------------------------------------------------------------------

    def test_old_build_keeps_the_project_list(self):
        project = self.listed()
        self.old_build(self.a)
        reply = self.api(self.a, "projects")
        self.assertEqual(set(reply) - {"ok", "at"}, {"items"})
        self.assertEqual([row["id"] for row in reply["items"]], [project.pk])
        self.api(self.a, f"projects/{project.pk}", status=404)
        self.api(self.a, "projects/start", START, 404)
        self.api(self.a, f"projects/{project.pk}/team", {"op": "todo-add", "title": "Hi"}, 404)
        self.assertFalse(m.Project.objects.filter(title="Smart irrigation").exists())

    # ---- Start a project -------------------------------------------------------------------------------------------

    def test_a_member_starts_a_project_from_the_app(self):
        catalogue = self.api(self.a, "projects")
        self.assertTrue(catalogue["canStart"])
        self.assertEqual(catalogue["roles"], list(teams.ROLES))
        self.assertEqual([row[:2] for row in catalogue["tabs"]],
                         [["all", "All projects"], ["for-you", "For you"], ["teams", "My teams"], ["saved", "Saved"]])
        made = self.api(self.a, "projects/start", START)
        self.assertEqual(made["message"], teams.STARTED)
        project = m.Project.objects.get(pk=made["id"])
        self.assertEqual((project.lead, project.created_by, project.repository, project.stage.name),
                         (self.member, self.member, "https://github.com/example/irrigation", "Idea"))
        opening = Opening.objects.get(project=project)
        self.assertTrue(opening.waiting_check)
        self.assertEqual(opening.roles.splitlines(), ["Electronics", "Coding"])
        self.assertTrue(Event.objects.filter(key=f"project_started:{project.pk}").exists())
        self.assertTrue(m.Notice.objects.filter(workspace=self.staff, event_key=f"engage:project-check:{project.pk}").exists())
        # The website's reasons, word for word.
        missing = self.api(self.a, "projects/start", {**START, "title": ""}, 422)
        self.assertIn("title", missing["fields"])
        set_feature("project_start", False)
        self.assertFalse(self.api(self.a, "projects")["canStart"])
        off = self.api(self.a, "projects/start", START, 403)
        self.assertTrue(off["error"].startswith("Starting a project here is switched off for now."))
        set_feature("project_start", True)
        for _ in range(teams.STARTS_PER_DAY - 1):
            self.api(self.a, "projects/start", START)
        many = self.api(self.a, "projects/start", START, 422)
        self.assertEqual(many["error"], "You've started a few projects today. Please wait a day before starting another.")

    # ---- The team space --------------------------------------------------------------------------------------------

    def test_the_team_space_from_the_app(self):
        project = m.Project.objects.get(pk=self.api(self.a, "projects/start", START)["id"])
        page = self.api(self.a, f"projects/{project.pk}")
        self.assertEqual((page["state"], page["waitingCheck"]), ("lead", True))
        space = page["space"]
        self.assertEqual((space["mine"], space["lead"], space["held"], space["todos"]), (True, True, True, []))
        self.assertEqual(space["team"], [{"id": self.member.pk, "name": name_of(self.member), "me": True}])
        team = f"projects/{project.pk}/team"
        self.assertEqual(self.api(self.a, team, {"op": "todo-add", "title": " "}, 422)["error"], "Write what needs doing first.")
        added = self.api(self.a, team, {"op": "todo-add", "title": "Ask five farmers how they water", "owner": str(self.member.pk)})
        self.assertEqual(added["message"], "Added to the team's list.")
        todo = ProjectTodo.objects.get(project=project)
        row = self.api(self.a, f"projects/{project.pk}")["space"]["todos"][0]
        self.assertEqual((row["title"], row["done"], row["canRemove"]), ("Ask five farmers how they water", False, True))
        self.assertEqual(self.api(self.a, team, {"op": "todo-done", "todo": str(todo.pk)})["message"], "Done. Nice work.")
        row = self.api(self.a, f"projects/{project.pk}")["space"]["todos"][0]
        self.assertTrue(row["done"] and row["note"].startswith("Done by "))
        # Links: only the lead, and only web addresses.
        bad = self.api(self.a, team, {"op": "links", "repository": "not a link", "demo_url": ""}, 422)
        self.assertEqual(bad["error"], "Check the links: each should be a web address.")
        self.assertEqual(self.api(self.a, team, {"op": "links", "repository": "github.com/x/y", "demo_url": ""})["message"], "Links saved.")
        self.assertEqual(self.api(self.a, f"projects/{project.pk}")["space"]["links"],
                         {"repository": "https://github.com/x/y", "demo": "", "canEdit": True})
        # Someone outside the team can't open a project still waiting for the DigiNorth team's look.
        self.api(self.c, f"projects/{project.pk}", status=404)
        self.api(self.c, team, {"op": "todo-add", "title": "Sneak"}, 404)
        # Invite a member by name: they say yes or no in the app.
        invitees = self.api(self.a, f"projects/{project.pk}")["space"]["invitees"]
        self.assertIn(self.mentor.pk, [row["id"] for row in invitees])
        sent = self.api(self.a, team, {"op": "invite", "member": str(self.mentor.pk), "message": "We need someone who can solder"})
        self.assertTrue(sent["message"].startswith("Invitation sent."))
        self.assertEqual(self.api(self.a, f"projects/{project.pk}")["space"]["invited"], [name_of(self.mentor)])
        theirs = self.api(self.b, f"projects/{project.pk}")
        self.assertEqual((theirs["state"], theirs["inviteNote"]), ("invited", "We need someone who can solder"))
        self.assertEqual(theirs["invitedBy"], name_of(self.member))
        joined = self.api(self.b, team, {"op": "invite-answer", "answer": "yes"})
        self.assertEqual(joined["message"], f"You're on the {project.title} team.")
        theirs = self.api(self.b, f"projects/{project.pk}")
        self.assertEqual((theirs["state"], theirs["space"]["mine"], theirs["space"]["lead"]), ("team", True, False))
        # A team member ticks things off but can't change the links or remove someone else's to-do.
        self.api(self.b, team, {"op": "links", "repository": "", "demo_url": ""}, 403)
        self.api(self.b, team, {"op": "todo-delete", "todo": str(todo.pk)}, 403)
        self.assertFalse(self.api(self.b, f"projects/{project.pk}")["space"]["todos"][0]["canRemove"])
        set_feature("team_space", False)
        self.assertIsNone(self.api(self.a, f"projects/{project.pk}")["space"])
        self.api(self.a, team, {"op": "todo-add", "title": "Off"}, 403)

    # ---- The catalogue, joining and saving -------------------------------------------------------------------------

    def test_catalogue_tiles_one_tap_ask_and_save(self):
        project = self.listed()
        catalogue = self.api(self.a, "projects?tab=all")
        tile = next(row for row in catalogue["tiles"] if row["id"] == project.pk)
        self.assertEqual((tile["title"], tile["tags"], tile["saved"], tile["cover"]),
                         ("Bus tracker", ["Coding", "Design"], False, project.pk % 4 + 1))
        self.assertTrue(tile["blurb"].startswith("Students wait for buses."))
        self.assertEqual(len(catalogue["items"]), 1)        # the earlier list is still there for the portfolio
        self.assertEqual(self.api(self.a, f"projects/{project.pk}/save", {"on": "yes"})["message"],
                         "Saved Bus tracker. It stays on Projects to join for when you're ready.")
        saved = self.api(self.a, "projects?tab=saved")
        self.assertEqual((saved["tab"], [row["id"] for row in saved["tiles"]], saved["tiles"][0]["saved"]), ("saved", [project.pk], True))
        self.api(self.a, f"projects/{project.pk}/save", {"on": "no"})
        self.assertFalse(Dismissal.objects.filter(member=self.member, kind="saved").exists())
        self.assertEqual(self.api(self.a, "projects?tab=saved")["empty"],
                         "Nothing saved yet. Press the bookmark on a project to keep it here for later.")
        page = self.api(self.a, f"projects/{project.pk}")
        self.assertEqual(page["state"], "open")
        self.assertEqual(page["first"], {"kind": "task", "title": "A first task for someone new", "text": "Map one bus stop near you"})
        self.assertTrue(page["about"].endswith("leads this project. Looking for: Someone who can code"))
        # One tap: the request goes without a note, and the website says what happens next.
        asked = self.api(self.a, f"projects/{project.pk}/ask", {})
        self.assertTrue(asked["message"].startswith("Request sent. ") and "will reply here" in asked["message"])
        again = self.api(self.a, f"projects/{project.pk}/ask", {})
        self.assertEqual(again["message"], "You've already asked to join Bus tracker.")
        self.assertEqual(JoinRequest.objects.filter(member=self.member).count(), 1)
        page = self.api(self.a, f"projects/{project.pk}")
        self.assertEqual(page["state"], "asked")
        self.assertTrue(page["sent"])
        # The lead sees it waiting, on the catalogue and on the project page.
        lead = self.api(self.c, "projects")
        self.assertEqual((lead["waiting"], lead["lead"][0]["waiting"], lead["lead"][0]["open"]), (1, 1, True))
        request_row = JoinRequest.objects.get(member=self.member)
        self.assertEqual(self.api(self.c, f"projects/{project.pk}")["requests"],
                         [{"id": request_row.pk, "name": name_of(self.member), "message": ""}])
        accepted = self.api(self.c, f"projects/{project.pk}/accept", {"request": str(request_row.pk)})
        self.assertTrue(accepted["message"].endswith("team and has been told."))
        self.assertEqual(self.api(self.a, f"projects/{project.pk}")["state"], "team")

    def test_not_for_me_and_a_full_team(self):
        project = self.listed(capacity=1)
        self.assertEqual(self.api(self.a, f"projects/{project.pk}")["state"], "full")
        self.assertEqual(self.api(self.a, f"projects/{project.pk}/dismiss", {})["message"],
                         "We won't suggest Bus tracker again unless you change your interests.")
        self.assertTrue(Dismissal.objects.filter(member=self.member, kind="project", target=project.pk).exists())
        full = self.api(self.a, f"projects/{project.pk}/ask", {}, 409)
        self.assertEqual(full["error"], "The Bus tracker team is full for now. You can still try its question or follow its updates.")
        Opening.objects.filter(project=project).update(closed=timezone.now())
        self.assertEqual(self.api(self.a, "projects?tab=all")["empty"],
                         "No project is looking for people right now. When one opens, it appears here and in your weekly email.")
