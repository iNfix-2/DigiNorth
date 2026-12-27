from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from config.accounts.models import EmailIdentity, Role, RoleAssignment, Scope
from config.operations import models as operations, policies
from config.people.access import assignments
from config.people import models as people, services


def workspace(name, role, *, scope=Scope.ECOSYSTEM, development_only=False):
    user = get_user_model().objects.create(username=name, first_name=name.title())
    identity = EmailIdentity.objects.create(user=user, email=f"{name}@example.test", development_only=development_only)
    row = RoleAssignment.objects.create(identity=identity, role=role, scope=scope, is_default=True)
    if role == Role.MEMBER:
        people.Membership.objects.update_or_create(
            identity=identity, scope=scope, defaults={"status": people.MembershipStatus.ACTIVE},
        )
    return row


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class AmbassadorAssignmentNotificationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.manager = workspace("manager", Role.MANAGEMENT, development_only=True)
        people.WorkspaceGrant.objects.create(workspace=cls.manager, capability=people.Capability.SUPPORT)
        cls.member = workspace("member", Role.MEMBER)
        cls.member_record = people.Membership.objects.get(identity=cls.member.identity, scope=Scope.ECOSYSTEM)
        cls.ambassador = workspace("ambassador", Role.AMBASSADOR)
        cls.replacement = workspace("replacement", Role.AMBASSADOR)
        cls.outside = workspace("outside", Role.AMBASSADOR, scope=Scope.ACADEMY)

    def assign(self, ambassador, *, status=people.SupportStatus.TRACK, reason=""):
        return services.assign_ambassador(self.manager, self.member_record, {
            "ambassador": ambassador, "active": True, "status": status, "reason": reason,
        }, uuid4())

    def notices_for(self, workspace):
        return operations.Notice.objects.filter(workspace=workspace, kind="member")

    def test_new_assignment_notifies_both_participants_and_queues_email(self):
        self.assign(self.ambassador)
        for recipient in (self.ambassador, self.member):
            notice = self.notices_for(recipient).get()
            self.assertIsNone(notice.read)
            self.assertEqual(notice.target, self.member_record.pk)
            self.assertIn("Member:", notice.body)
            self.assertIn("Operational scope: DigiNorth Ecosystem", notice.body)
            self.assertEqual(notice.link, f"/people/member/{self.member_record.pk}/")
            self.assertTrue(operations.NotificationEmail.objects.filter(notice=notice, recipient=recipient).exists())
            self.assertIn(notice, policies.visible_notices(recipient))
        self.assertEqual(self.notices_for(self.ambassador).get().title, "New Member Assignment")
        self.assertTrue(assignments(self.ambassador).filter(member=self.member_record).exists())

    def test_reassignment_ends_prior_assignment_and_notifies_all_affected_people(self):
        self.assign(self.ambassador)
        self.assign(self.replacement, reason="Handoff")
        self.assertTrue(self.notices_for(self.ambassador).filter(title="Ambassador assignment ended").exists())
        self.assertTrue(self.notices_for(self.replacement).filter(title="Member reassigned to you").exists())
        self.assertTrue(self.notices_for(self.member).filter(title="Your ambassador support has changed").exists())
        self.assertEqual(assignments(self.replacement).count(), 1)

    def test_status_update_and_end_are_notified_once_per_event(self):
        self.assign(self.ambassador)
        self.assign(self.ambassador, status=people.SupportStatus.SUPPORT)
        assignment = people.SupportAssignment.objects.get(member=self.member_record, ambassador=self.ambassador)
        services.end_support(self.manager, assignment, "Support complete", uuid4())
        self.assertTrue(self.notices_for(self.ambassador).filter(title="Member assignment updated").exists())
        self.assertTrue(self.notices_for(self.member).filter(title="Ambassador assignment ended").exists())
        self.assertEqual(self.notices_for(self.ambassador).values_list("event_key", flat=True).distinct().count(),
                         self.notices_for(self.ambassador).count())

    def test_cross_scope_ambassadors_cannot_be_assigned_or_receive_notices(self):
        from django.core.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            self.assign(self.outside)
        self.assertFalse(self.notices_for(self.outside).exists())
