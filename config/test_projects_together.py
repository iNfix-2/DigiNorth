"""Projects together: any member can start a project (listed after the DigiNorth team's quick look), and a team works on
it together: to-dos, team updates, invitations answered by the member, and links. Both switches are tested off too."""
from django.test import TestCase, override_settings
from django.urls import reverse

from config.accounts.models import Role, Scope
from config.behaviour.features import set_feature
from config.engage.models import JoinRequest, Opening, Post, ProjectTodo
from config.operations import models as om
from config.operations.models import Notice
from config.people.models import AuditEvent
from config.test_people import workspace

START = {"title": "Smart irrigation", "about": "Farmers water by guess. We want a cheap soil sensor.", "roles": ["Electronics", "Coding"],
         "looking_for": "Someone who has used Arduino", "link": "github.com/example/irrigation"}


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class ProjectsTogetherTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.lead = workspace("tolu", Role.MEMBER, Scope.ECOSYSTEM)
        cls.peer = workspace("musa", Role.MEMBER, Scope.ECOSYSTEM)
        cls.other = workspace("ngozi", Role.MEMBER, Scope.ECOSYSTEM)
        cls.manager = workspace("ptmanager", Role.MANAGEMENT, Scope.ECOSYSTEM)
        om.ProjectStage.objects.create(scope=Scope.ECOSYSTEM, name="Idea", position=1)
        om.ProjectStage.objects.create(scope=Scope.ECOSYSTEM, name="Building", position=2)

    def use(self, who):
        self.client.force_login(who.identity.user)

    def start(self, **extra):
        self.use(self.lead)
        response = self.client.post(reverse("project-start"), {**START, **extra})
        project = om.Project.objects.filter(lead=self.lead).order_by("-pk").first()
        return response, project

    def team(self, project, **data):
        return self.client.post(reverse("project-team", args=[project.pk]), data)

    # ---- Starting ---------------------------------------------------------------------------------------------------

    def test_a_member_starts_a_project_in_one_form(self):
        self.use(self.lead)
        page = self.client.get(reverse("open-projects"))
        self.assertContains(page, "Start a project")
        form = self.client.get(reverse("project-start"))
        self.assertContains(form, "a final-year project")
        response, project = self.start()
        self.assertRedirects(response, reverse("project-page", args=[project.pk]), fetch_redirect_response=False)
        self.assertEqual((project.title, project.stage.name, project.created_by, project.repository),
                         ("Smart irrigation", "Idea", self.lead, "https://github.com/example/irrigation"))
        opening = Opening.objects.get(project=project)
        self.assertTrue(opening.waiting_check and opening.closed)
        self.assertEqual(opening.roles, "Electronics\nCoding")
        self.assertTrue(Notice.objects.filter(workspace=self.manager, event_key=f"engage:project-check:{project.pk}").exists())
        self.assertTrue(AuditEvent.objects.filter(action="project-started", target=project.pk).exists())
        mine = self.client.get(reverse("project-page", args=[project.pk]))
        self.assertContains(mine, "Only your team can see this project for now.")
        self.assertContains(mine, "To-do")
        self.assertContains(mine, "Invite someone")
        self.assertNotContains(mine, "Post an update")             # Community updates wait for the listing
        self.assertNotContains(mine, "Open it to new members")     # only staff can list it
        self.assertIn(project, [row["project"] for row in self.client.get(reverse("open-projects") + "?tab=teams").context["tiles"]])

    def test_waiting_projects_are_hidden_and_the_lead_cannot_list_it_alone(self):
        _response, project = self.start()
        self.client.post(reverse("open-projects"), {"op": "open", "project": project.pk})
        self.assertTrue(Opening.objects.get(project=project).waiting_check)
        self.assertIsNotNone(Opening.objects.get(project=project).closed)
        self.use(self.other)
        self.assertEqual(self.client.get(reverse("project-page", args=[project.pk])).status_code, 404)
        self.assertNotIn(project, [row["project"] for row in self.client.get(reverse("open-projects")).context["tiles"]])
        self.client.post(reverse("open-projects"), {"op": "ask", "project": project.pk})
        self.assertFalse(JoinRequest.objects.exists())

    def test_three_a_day(self):
        for n in range(3):
            self.start(title=f"Project {n}")
        response, _project = self.start(title="One too many")
        self.assertContains(response, "Please wait a day")
        self.assertEqual(om.Project.objects.filter(lead=self.lead).count(), 3)

    def test_only_members_start_projects_and_the_switch_turns_it_off(self):
        self.use(self.manager)
        self.assertEqual(self.client.get(reverse("project-start")).status_code, 403)
        set_feature("project_start", False)
        self.use(self.lead)
        self.assertRedirects(self.client.get(reverse("project-start")), reverse("open-projects"), fetch_redirect_response=False)
        self.assertNotContains(self.client.get(reverse("open-projects")), "Start a project")

    # ---- The DigiNorth team's quick look ------------------------------------------------------------------------------

    def test_listing_shows_it_to_everyone(self):
        _response, project = self.start()
        self.use(self.manager)
        page = self.client.get(reverse("new-projects"))
        self.assertContains(page, "Smart irrigation")
        self.assertContains(page, "Electronics, Coding")
        self.assertContains(self.client.get(reverse("operations:index", args=["insights"])), "New projects (1)")
        opening = Opening.objects.get(project=project)
        self.client.post(reverse("new-projects"), {"opening": opening.pk, "op": "list"})
        opening.refresh_from_db()
        self.assertEqual((opening.waiting_check, opening.closed), (False, None))
        self.assertTrue(Notice.objects.filter(workspace=self.lead, event_key=f"engage:project-listed:{project.pk}").exists())
        self.use(self.other)
        self.assertEqual(self.client.get(reverse("project-page", args=[project.pk])).status_code, 200)
        self.assertIn(project, [row["project"] for row in self.client.get(reverse("open-projects")).context["tiles"]])
        self.use(self.lead)
        listed = self.client.get(reverse("project-page", args=[project.pk]))
        self.assertNotContains(listed, "Only your team can see this project")
        self.assertContains(listed, "Post an update")

    def test_not_listing_needs_a_reason_and_keeps_it_off(self):
        _response, project = self.start()
        opening = Opening.objects.get(project=project)
        self.use(self.manager)
        self.client.post(reverse("new-projects"), {"opening": opening.pk, "op": "hold", "note": ""})
        self.assertTrue(Opening.objects.get(pk=opening.pk).waiting_check)
        self.client.post(reverse("new-projects"), {"opening": opening.pk, "op": "hold", "note": "DigiNorth doesn't host forex projects."})
        notice = Notice.objects.get(workspace=self.lead, event_key=f"engage:project-held:{project.pk}")
        self.assertEqual(notice.body, "DigiNorth doesn't host forex projects.")
        self.use(self.lead)
        self.client.post(reverse("open-projects"), {"op": "open", "project": project.pk})
        self.assertIsNotNone(Opening.objects.get(pk=opening.pk).closed)   # the lead can't list it after all
        self.assertContains(self.client.get(reverse("project-page", args=[project.pk])), "To-do")   # the team space still works
        self.use(self.lead)
        self.assertEqual(self.client.get(reverse("new-projects")).status_code, 403)

    # ---- Working together -------------------------------------------------------------------------------------------

    def test_todos(self):
        _response, project = self.start()
        self.team(project, op="todo-add", title="  Ask five   farmers how they water  ", owner="")
        todo = ProjectTodo.objects.get()
        self.assertEqual((todo.title, todo.owner), ("Ask five farmers how they water", None))
        self.team(project, op="todo-done", todo=todo.pk)
        todo.refresh_from_db()
        self.assertEqual(todo.done_by, self.lead)
        self.team(project, op="todo-undo", todo=todo.pk)
        todo.refresh_from_db()
        self.assertIsNone(todo.done)
        self.assertContains(self.client.get(reverse("project-page", args=[project.pk])), "Anyone can pick this up")
        # Someone not on the team can't change the list.
        Opening.objects.filter(project=project).update(waiting_check=False, closed=None)
        self.use(self.other)
        self.assertContains(self.client.get(reverse("project-page", args=[project.pk])), "Ask five farmers how they water")
        self.assertEqual(self.team(project, op="todo-add", title="Spam").status_code, 403)
        self.assertEqual(self.team(project, op="todo-done", todo=todo.pk).status_code, 403)

    def test_invitations_are_answered_by_the_member(self):
        _response, project = self.start()
        self.team(project, op="invite", member=self.peer.pk, message="We need someone who can solder")
        row = JoinRequest.objects.get(member=self.peer)
        self.assertEqual((row.invited_by, row.decided), (self.lead, None))
        self.assertTrue(Notice.objects.filter(workspace=self.peer, title__contains="invited you to join Smart irrigation").exists())
        # The lead can't say yes for them, and it isn't in the lead's list of requests.
        self.assertEqual(self.client.post(reverse("open-projects"), {"op": "accept", "request": row.pk}).status_code, 404)
        self.assertEqual(self.client.get(reverse("project-page", args=[project.pk])).context["manage"]["waiting"], [])
        self.use(self.peer)
        page = self.client.get(reverse("project-page", args=[project.pk]))   # an invited member can open a waiting project
        self.assertEqual(page.context["state"], "invited")
        self.assertContains(page, "Join the team")
        self.assertContains(page, "We need someone who can solder")
        response = self.team(project, op="invite-answer", answer="yes")
        self.assertTrue(om.ProjectMember.objects.filter(project=project, participant=self.peer, ended=None).exists())
        self.assertTrue(Notice.objects.filter(workspace=self.lead, title__contains="joined Smart irrigation").exists())
        # Now on the team: they can add to the list and be put down for things.
        self.team(project, op="todo-add", title="Buy a sensor", owner=self.lead.pk)
        self.assertEqual(ProjectTodo.objects.get().owner, self.lead)
        self.assertTrue(Notice.objects.filter(workspace=self.lead, title__contains="put you down for: Buy a sensor").exists())

    def test_saying_no_and_being_asked_again(self):
        _response, project = self.start()
        Opening.objects.filter(project=project).update(waiting_check=False, closed=None)
        self.team(project, op="invite", member=self.peer.pk)
        self.use(self.peer)
        self.assertEqual(self.client.get(reverse("project-page", args=[project.pk])).context["state"], "invited")
        self.team(project, op="invite-answer", answer="no")
        self.assertFalse(om.ProjectMember.objects.filter(participant=self.peer).exists())
        self.assertEqual(self.client.get(reverse("project-page", args=[project.pk])).context["state"], "open")
        self.use(self.lead)
        self.team(project, op="invite", member=self.peer.pk)
        self.assertIsNone(JoinRequest.objects.get(member=self.peer).decided)

    def test_team_updates_and_links(self):
        _response, project = self.start()
        # Community is seen by everyone, so a project waiting for the team's look gets no updates there yet.
        self.assertContains(self.client.get(reverse("project-page", args=[project.pk])), "use the to-do list to keep each other up to date")
        self.client.post(reverse("community-feed"), {"body": "This week we tested two sensors.", "kind": "update", "project": project.pk})
        self.assertFalse(Post.objects.exists())
        Opening.objects.filter(project=project).update(waiting_check=False, closed=None)
        self.assertContains(self.client.get(reverse("project-page", args=[project.pk])), "Post update")
        self.client.post(reverse("community-feed"), {"body": "This week we tested two sensors.", "kind": "update", "project": project.pk})
        self.assertEqual(Post.objects.get().kind, Post.Kind.PROJECT)
        self.assertContains(self.client.get(reverse("project-page", args=[project.pk])), "This week we tested two sensors.")
        self.team(project, op="links", repository="drive.google.com/x", demo_url="")
        project.refresh_from_db()
        self.assertEqual(project.repository, "https://drive.google.com/x")
        self.team(project, op="invite", member=self.peer.pk)
        self.use(self.peer)
        self.team(project, op="invite-answer", answer="yes")
        self.assertEqual(self.team(project, op="links", repository="https://evil.example").status_code, 403)

    def test_switched_off_the_project_page_is_as_before(self):
        _response, project = self.start()
        set_feature("team_space", False)
        page = self.client.get(reverse("project-page", args=[project.pk]))
        self.assertNotContains(page, 'id="todos"')
        self.assertEqual(self.team(project, op="todo-add", title="x").status_code, 403)
