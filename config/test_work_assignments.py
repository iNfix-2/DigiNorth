from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from config.accounts.models import EmailIdentity, Role, RoleAssignment, Scope
from config.operations import models as m, policies as p, services as s
from config.operations.forms import task_form
from config.people.models import Membership, MembershipStatus, WorkspaceGrant


def workspace(name, role, *, development_only, scope=Scope.ECOSYSTEM, first_name=None):
    user = get_user_model().objects.create(username=name, first_name=first_name or name.title())
    identity = EmailIdentity.objects.create(user=user, email=f"{name}@example.test", development_only=development_only)
    assignment = RoleAssignment.objects.create(identity=identity, role=role, scope=scope, is_default=True)
    if role == Role.MEMBER:
        Membership.objects.update_or_create(identity=identity, scope=scope, defaults={"status": MembershipStatus.ACTIVE})
    return assignment


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class WorkAssignmentRegressionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.manager = workspace("manager", Role.MANAGEMENT, development_only=True, first_name="Management")
        WorkspaceGrant.objects.create(workspace=cls.manager, capability=p.GRANTS["work"])
        cls.adeola = workspace("adeola", Role.AMBASSADOR, development_only=False, first_name="Adeola Victor")
        cls.oyewale = workspace("oyewale", Role.MEMBER, development_only=False, first_name="Oyewale Victor")
        cls.rhema_member = workspace("rhema", Role.MEMBER, development_only=False, first_name="Rhema Lead")
        cls.rhema = RoleAssignment.objects.create(identity=cls.rhema_member.identity, role=Role.AMBASSADOR,
                                                   scope=Scope.ECOSYSTEM)
        cls.victor_member = workspace("victor", Role.MEMBER, development_only=False, first_name="Victor Adeola")
        cls.victor = RoleAssignment.objects.create(identity=cls.victor_member.identity, role=Role.AMBASSADOR,
                                                    scope=Scope.ECOSYSTEM)
        cls.demo_member = workspace("demo", Role.MEMBER, development_only=True, first_name="Demo User")
        cls.other_scope = workspace("outside", Role.MEMBER, development_only=False, scope=Scope.ACADEMY)
        cls.unprivileged = workspace("unprivileged", Role.MANAGEMENT, development_only=True)

    def task_url(self):
        return reverse("operations:action", args=["task", "create", 0])

    def test_management_sees_only_genuine_eligible_assignees_once_and_in_order(self):
        assignees = list(p.assignees(self.manager))
        self.assertEqual([p.assignee_name(row) for row in assignees], [
            "Adeola Victor (Ambassador)", "Oyewale Victor (Member)",
            "Rhema Lead (Ambassador)", "Victor Adeola (Ambassador)",
        ])
        self.assertNotIn(self.demo_member, assignees)
        self.assertNotIn(self.other_scope, assignees)
        self.assertNotIn(self.rhema_member, assignees)
        self.assertNotIn(self.victor_member, assignees)

    def test_non_management_population_partition_remains_in_force(self):
        self.assertEqual(list(p.assignees(self.demo_member)), [self.demo_member])
        self.assertFalse(p.actors(self.manager).filter(pk=self.adeola.pk).exists())
        self.assertFalse(p.scoped(m.Task, self.manager).filter(demo=False).exists())

    def test_assignment_form_is_complete_and_ambassador_reports_are_restricted(self):
        form = task_form(self.manager)
        self.assertFalse(form.fields["reviewer"].required)
        self.assertFalse(form.fields["due"].required)
        self.assertEqual([p.assignee_name(row) for row in form.fields["assignee"].queryset], [
            "Adeola Victor (Ambassador)", "Oyewale Victor (Member)",
            "Rhema Lead (Ambassador)", "Victor Adeola (Ambassador)",
        ])
        report = task_form(self.manager, data={"report": "on"})
        self.assertEqual({row.role for row in report.fields["assignee"].queryset}, {Role.AMBASSADOR})

    def test_management_can_assign_members_and_ambassadors_without_optional_metadata(self):
        for assignee in (self.oyewale, self.adeola):
            s.create_task(self.manager, {
                "token": uuid4(), "title": f"Task for {assignee.pk}", "description": "Complete this work.",
                "assignee": assignee, "status": m.Task.Status.ASSIGNED, "priority": "normal",
            })
        tasks = list(m.Task.objects.order_by("pk"))
        self.assertEqual([task.assignee_id for task in tasks], [self.oyewale.pk, self.adeola.pk])
        self.assertTrue(all(task.reviewer_id is None and task.due is None for task in tasks))
        self.assertEqual(m.Notice.objects.filter(kind="task").count(), 2)
        self.assertTrue(all(p.records(task.assignee, "task").filter(pk=task.pk).exists() for task in tasks))

    def test_unprivileged_management_cannot_assign_and_created_task_is_not_general_data_access(self):
        task = m.Task.objects.create(scope=Scope.ECOSYSTEM, demo=False, created_by=self.manager,
            title="Assigned", description="Work", assignee=self.adeola)
        self.assertTrue(p.records(self.manager, "task").filter(pk=task.pk).exists())
        self.assertFalse(p.records(self.unprivileged, "task").filter(pk=task.pk).exists())
        self.assertFalse(p.can_manage(self.unprivileged, "work"))
