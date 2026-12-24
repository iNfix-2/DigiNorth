from datetime import timedelta
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from config.accounts.models import EmailIdentity, Role, RoleAssignment, Scope
from config.people import models as m


def workspace(name, role, scope=Scope.ACADEMY):
    user = get_user_model().objects.create_user(
        username=name, password="unused-test-password", first_name=name.capitalize(), last_name="Fixture",
    )
    identity = EmailIdentity.objects.create(user=user, email=f"{name}@example.test")
    return RoleAssignment.objects.create(identity=identity, role=role, scope=scope, is_default=True)


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class PeopleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.member = workspace("member", Role.MEMBER)
        cls.other = workspace("other", Role.MEMBER)
        cls.outside = workspace("outside", Role.MEMBER, Scope.ECOSYSTEM)
        cls.ambassador = workspace("ambassador", Role.AMBASSADOR)
        cls.manager = workspace("manager", Role.MANAGEMENT)
        cls.readonly = workspace("readonly", Role.MANAGEMENT)
        cls.program = m.ProgramReference.objects.create(scope=Scope.ACADEMY, name="Technology", academy=True)
        cls.member_record = m.Membership.objects.get(identity=cls.member.identity, scope=Scope.ACADEMY)
        cls.other_record = m.Membership.objects.get(identity=cls.other.identity, scope=Scope.ACADEMY)
        cls.outside_record = m.Membership.objects.get(identity=cls.outside.identity, scope=Scope.ECOSYSTEM)
        cls.member_record.program = cls.program
        cls.member_record.save(update_fields=["program"])
        cls.assignment = m.SupportAssignment.objects.create(member=cls.member_record, ambassador=cls.ambassador)
        cls.application = m.Application.objects.create(
            applicant=cls.member.identity, program=cls.program, status=m.ApplicationStatus.SUBMITTED,
        )
        cls.draft = m.Application.objects.create(applicant=cls.other.identity, program=cls.program)
        for capability in m.Capability.values:
            if capability != m.Capability.APPOINT_MANAGEMENT:
                m.WorkspaceGrant.objects.create(workspace=cls.manager, capability=capability)

    def login(self, actor):
        self.client.force_login(actor.identity.user)

    def action(self, action, pk=0, **data):
        return self.client.post(reverse("people:action", args=[action, pk]), {"token": uuid4(), **data})

    def test_member_sign_in_people_and_dashboard_remain_available(self):
        self.assertEqual(self.client.get("/people/").status_code, 302)
        self.assertRedirects(self.client.post("/login/", {
            "email": self.member.identity.email, "password": "unused-test-password",
        }), "/dashboard/", fetch_redirect_response=False)
        self.assertRegex(self.client.get("/dashboard/").content.decode(), r"Good (morning|afternoon|evening), Member")
        self.assertContains(self.client.get("/people/"), "My profile and onboarding")
        self.assertEqual(self.client.get(f"/people/member/{self.other_record.pk}/").status_code, 404)
        self.assertEqual(self.client.get(f"/people/member/{self.other_record.pk}/photo/").status_code, 404)
        self.assertEqual(self.action("appoint", self.member_record.pk, role=Role.MANAGEMENT).status_code, 403)
        self.assertEqual(self.client.get("/people/?role=management").context["workspace"].role, Role.MEMBER)

    def test_profile_persists_and_onboarding_is_derived(self):
        self.login(self.member)
        self.assertEqual(self.client.get("/people/").context["onboarding"]["percent"], 25)
        m.Requirement.objects.filter(scope=Scope.ACADEMY, source=m.Requirement.Source.EDUCATION).update(weight=2)
        self.assertEqual(self.client.get("/people/").context["onboarding"]["percent"], 25)
        response = self.action("profile", first_name="New", last_name="Name", location="Kano", education="BSc",
                               interests="Software", role=Role.MANAGEMENT)
        self.assertContains(response, "Protected account and membership fields")
        self.assertContains(response, 'value="Kano"')
        self.assertEqual(self.action("profile", first_name="New", last_name="Name", phone="bad").status_code, 200)
        response = self.action("profile", first_name="New", last_name="Name", location="Kano", education="BSc",
                               interests="Software", occupation="Engineer", biography="About me")
        self.assertRedirects(response, "/people/")
        self.client.logout()
        self.login(self.member)
        self.assertContains(self.client.get("/people/"), "New Name")
        self.assertEqual(self.client.get("/people/").context["onboarding"]["percent"], 50)
        dashboard = self.client.get("/dashboard/")
        self.assertEqual(dashboard.context["onboarding"]["profile"]["percent"], 100)
        self.assertEqual(dashboard.context["onboarding"]["percent"], 50)
        profile_step = next(step for step in dashboard.context["onboarding"]["steps"] if step["field"] == "location")
        self.assertIsNotNone(profile_step["date"])
        self.member.refresh_from_db()
        self.assertEqual(self.member.role, Role.MEMBER)
        response = self.client.post("/people/action/profile/0/?field=education", {"education": "MSc"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(m.Profile.objects.get(identity=self.member.identity).location, "Kano")

    def test_photo_validation_and_private_serving(self):
        self.login(self.member)
        invalid = SimpleUploadedFile("bad.png", b"<html>not a photo", content_type="image/png")
        self.assertContains(self.action("photo", photo=invalid), "Choose a valid")
        photo = BytesIO()
        Image.new("RGB", (100, 100), "blue").save(photo, format="PNG")
        self.assertEqual(self.action("photo", photo=SimpleUploadedFile("photo.png", photo.getvalue())).status_code, 302)
        response = self.client.get("/people/photo/")
        self.assertEqual(response.headers["Content-Type"], "image/jpeg")
        self.assertTrue(response.content.startswith(b"\xff\xd8"))
        self.login(self.other)
        self.assertEqual(self.client.get(f"/people/member/{self.member_record.pk}/photo/").status_code, 404)
        self.login(self.member)
        replacement = BytesIO()
        Image.new("RGB", (100, 100), "red").save(replacement, format="WEBP")
        self.assertEqual(self.action("photo", photo=SimpleUploadedFile("fake.exe", replacement.getvalue())).status_code, 302)
        self.assertNotEqual(response.content, self.client.get("/people/photo/").content)
        self.assertEqual(self.action("photo", remove="on").status_code, 302)
        self.assertEqual(self.client.get("/people/photo/").status_code, 404)
        self.assertFalse(self.client.get("/dashboard/").context["has_photo"])

    def test_onboarding_acknowledgement_verification_and_scope(self):
        guidelines = m.Requirement.objects.get(scope=Scope.ACADEMY, source=m.Requirement.Source.GUIDELINES)
        orientation = m.Requirement.objects.get(scope=Scope.ACADEMY, source=m.Requirement.Source.ORIENTATION)

        def url(item, member=self.member_record):
            return reverse("people:onboarding_complete", args=[member.pk, item.pk])

        self.login(self.member)
        self.assertEqual(self.client.get(url(guidelines)).status_code, 405)
        self.assertEqual(self.client.post(url(guidelines), {"version": 1}).status_code, 403)
        guidelines.material = "Test-only guidelines"
        guidelines.save()
        self.assertEqual(self.client.post(url(guidelines, self.other_record), {"version": 1}).status_code, 404)
        for _ in range(2):
            self.assertRedirects(self.client.post(url(guidelines), {"version": 1}), "/people/")
        self.assertEqual(m.RequirementCompletion.objects.filter(requirement=guidelines).count(), 1)
        self.assertEqual(m.RequirementCompletion.objects.get(requirement=guidelines).actor, self.member)
        self.assertEqual(self.client.get("/dashboard/").context["onboarding"]["percent"], 50)

        orientation.material = "Test-only orientation"
        orientation.method = m.Requirement.Method.MANAGEMENT
        orientation.save()
        self.assertEqual(self.client.post(url(orientation), {"version": 1}).status_code, 403)
        self.login(self.readonly)
        self.assertEqual(self.client.post(url(orientation), {"version": 1}).status_code, 403)
        self.login(self.manager)
        self.assertEqual(self.client.post(url(orientation, self.outside_record), {"version": 1}).status_code, 404)
        foreign = m.Requirement.objects.get(scope=Scope.ECOSYSTEM, source=m.Requirement.Source.ORIENTATION)
        self.assertEqual(self.client.post(url(foreign), {"version": 1}).status_code, 404)
        self.assertEqual(self.client.post(url(orientation), {"version": 1}).status_code, 302)
        self.assertEqual(m.RequirementCompletion.objects.get(requirement=orientation).actor, self.manager)
        self.assertTrue(m.AuditEvent.objects.filter(action="onboarding_completed", actor=self.manager).exists())
        self.assertContains(self.client.get("/people/onboarding/?status=In+progress"), self.member_record.name)
        self.assertNotContains(self.client.get("/people/onboarding/?scope=ecosystem"), self.member_record.name)

        data = {"title": orientation.title, "description": "Arrange orientation", "position": 5,
                "required": "on", "method": m.Requirement.Method.AMBASSADOR, "material": orientation.material}
        edit_url = reverse("people:onboarding_edit", args=[orientation.pk])
        self.assertEqual(self.client.get(edit_url).status_code, 200)
        self.assertEqual(self.client.post(edit_url, data).status_code, 302)
        orientation.refresh_from_db()
        self.assertEqual(orientation.version, 2)
        self.login(self.ambassador)
        self.assertContains(self.client.get("/people/onboarding/"), self.member_record.name)
        self.assertNotContains(self.client.get("/people/onboarding/"), self.other_record.name)
        self.assertEqual(self.client.post(url(orientation, self.other_record), {"version": 2}).status_code, 404)
        self.assertEqual(self.client.post(url(orientation), {"version": 1}).status_code, 302)
        self.assertEqual(m.RequirementCompletion.objects.get(requirement=orientation).actor, self.manager)
        self.assertEqual(self.client.post(url(orientation), {"version": 2}).status_code, 302)
        self.assertEqual(m.RequirementCompletion.objects.get(requirement=orientation).actor, self.ambassador)

    def test_onboarding_without_requirements(self):
        self.login(self.member)
        m.Requirement.objects.filter(scope=Scope.ACADEMY).delete()
        progress = self.client.get("/people/").context["onboarding"]
        self.assertEqual((progress["state"], progress["percent"]), ("Not configured", 0))

    def test_ambassador_lists_stats_search_and_direct_urls_are_scoped(self):
        self.login(self.ambassador)
        self.assertEqual(self.client.get("/people/").context["chart_total"], 1)
        self.assertEqual(self.client.get("/people/", {"q": self.member_record.reference, "status": "track"}).context["page"].paginator.count, 1)
        self.assertEqual(self.client.get("/people/", {"q": "other"}).context["page"].paginator.count, 0)
        self.assertEqual(self.client.get(f"/people/member/{self.other_record.pk}/").status_code, 404)
        self.assertEqual(self.client.get("/people/?export=csv").status_code, 403)
        self.assertEqual(self.action("decision", self.application.pk).status_code, 403)
        self.assertEqual(self.action("appoint", self.member_record.pk).status_code, 403)
        response = self.client.get("/people/?tab=cases", HTTP_X_PEOPLE_FRAGMENT="records")
        self.assertContains(response, "People records")
        self.assertNotContains(response, "<!doctype html>")

    def test_search_finds_people_only_where_they_are_visible(self):
        found = lambda actor, words: (self.login(actor), [row["title"] for row in self.client.get("/search/", {"q": words}).context["rows"]])[1]
        self.assertEqual(found(self.manager, "Other"), ["Other Fixture"])
        self.assertEqual(found(self.manager, "other@example.test"), ["Other Fixture"])
        self.assertEqual(found(self.manager, "Outside"), [])
        self.assertEqual(found(self.ambassador, "Member"), ["Member Fixture"])
        self.assertEqual(found(self.ambassador, "member@example.test"), [])
        self.assertEqual(found(self.ambassador, "Other"), [])
        self.assertEqual(found(self.member, "Fixture"), [])

    def test_member_opening_their_own_record_sees_their_own_page(self):
        self.login(self.member)
        self.assertRedirects(self.client.get(reverse("people:member", args=[self.member_record.pk])), "/people/")
        self.assertEqual(self.client.get(reverse("people:member", args=[self.other_record.pk])).status_code, 404)

    def test_support_case_note_follow_up_and_replay(self):
        self.login(self.ambassador)
        kwargs = {"token": str(uuid4()), "subject": "Help", "description": "Example", "priority": "normal"}
        url = reverse("people:action", args=["case-new", self.assignment.pk])
        for _ in range(2):
            self.assertEqual(self.client.post(url, kwargs).status_code, 302)
        case = m.SupportCase.objects.get(assignment=self.assignment)
        response = self.action("case-update", case.pk, note="Contacted member", status=m.CaseStatus.PROGRESS)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(m.SupportNote.objects.get(case=case).body, "Contacted member")
        when = timezone.now() + timedelta(days=2)
        self.assertEqual(self.action("follow-new", self.assignment.pk, subject="Follow-up", scheduled=when.isoformat()).status_code, 302)
        follow = m.FollowUp.objects.get(assignment=self.assignment)
        self.assertEqual(self.action("follow-outcome", follow.pk, status=m.FollowStatus.COMPLETE, outcome="Done").status_code, 302)
        follow.refresh_from_db()
        self.assertEqual(follow.status, m.FollowStatus.COMPLETE)
        m.SupportAssignment.objects.filter(pk=self.assignment.pk).update(active=False)
        self.assertEqual(self.client.get(f"/people/record/case/{case.pk}/").status_code, 404)

    def test_scoped_management_invitations_permissions_and_export(self):
        self.login(self.manager)
        self.assertEqual(self.client.get("/people/").context["page"].paginator.count, 2)
        self.assertEqual(self.client.get(f"/people/member/{self.outside_record.pk}/").status_code, 404)
        self.assertEqual(self.action("invite", email="visitor@example.test").status_code, 302)
        self.assertEqual(self.action("invite", email="Visitor@example.test").status_code, 302)
        self.assertEqual(m.Invitation.objects.count(), 1)
        get_user_model().objects.filter(pk=self.member.identity.user_id).update(first_name="=1+1")
        response = self.client.get("/people/", {"q": self.member_record.reference, "export": "csv"})
        self.assertContains(response, "'=1+1")
        self.assertNotContains(response, self.member.identity.email)
        self.assertNotContains(response, self.other_record.reference)
        self.login(self.readonly)
        self.assertEqual(self.action("invite", email="new@example.test").status_code, 403)
        self.assertEqual(self.client.get("/people/?export=csv").status_code, 403)
        self.assertEqual(self.client.get(f"/people/record/application/{self.application.pk}/").status_code, 403)

    @patch("config.people.actions.send_appointment_email", return_value=SimpleNamespace(id="appointment-email-123"))
    def test_appointment_stays_inactive_until_secure_activation_and_can_be_revoked(self, send_appointment_email):
        self.login(self.manager)
        fields = {"effective": timezone.localdate().isoformat(), "reason": "Approved", "responsibility": "Support"}
        denied = self.action("appoint", self.member_record.pk, role=Role.MANAGEMENT, **fields)
        self.assertContains(denied, "Select a valid choice")
        self.assertEqual(self.action("appoint", self.member_record.pk, role=Role.AMBASSADOR, **fields).status_code, 302)
        appointment = m.Appointment.objects.get(assignment__identity=self.member.identity)
        self.assertFalse(appointment.assignment.active)
        self.assertEqual(appointment.status, m.AppointmentStatus.PENDING)
        self.assertEqual(appointment.email_status, m.Invitation.EmailStatus.SENT)
        self.assertTrue(appointment.token_hash)
        send_appointment_email.assert_called_once()
        self.login(self.member)
        self.assertEqual(self.client.post("/dashboard/workspace/", {
            "workspace": appointment.assignment_id, "destination": "people",
        }).status_code, 403)
        manager_client = self.client_class()
        manager_client.force_login(self.manager.identity.user)
        response = manager_client.post(reverse("people:action", args=["appointment-update", appointment.pk]), {
            "token": uuid4(), "status": m.AppointmentStatus.REVOKED, "reason": "Assignment ended", "confirm": "on",
        })
        self.assertEqual(response.status_code, 302)
        response = manager_client.post(reverse("people:action", args=["appoint", self.member_record.pk]), {
            **fields, "role": Role.AMBASSADOR, "token": uuid4(), "reason": "New term approved",
        })
        self.assertEqual(response.status_code, 302)
        appointment.refresh_from_db()
        self.assertEqual(appointment.status, m.AppointmentStatus.PENDING)
        self.assertEqual(m.Appointment.objects.filter(assignment=appointment.assignment).count(), 1)
        self.assertEqual(m.AuditEvent.objects.get(reason="New term approved").previous["status"], "revoked")

    def test_human_application_review_private_document_and_audit(self):
        self.login(self.manager)
        self.assertEqual(self.client.get(f"/people/record/application/{self.draft.pk}/").status_code, 404)
        document = m.ApplicationDocument.objects.create(application=self.application, title="Portfolio", data=b"%PDF-fixture")
        url = reverse("people:document", args=[document.pk])
        response = self.client.get(url)
        self.assertEqual(response.content, b"%PDF-fixture")
        self.assertIn("attachment", response.headers["Content-Disposition"])
        self.assertEqual(self.action("decision", self.application.pk, status=m.ApplicationStatus.REVIEW,
                                     reason="Review started", confirm="on").status_code, 302)
        self.assertEqual(self.action("decision", self.application.pk, status=m.ApplicationStatus.ACCEPTED,
                                     reason="Panel approved", evidence="Panel decision 10", confirm="on").status_code, 302)
        self.application.refresh_from_db()
        self.assertEqual(self.application.reviewer, self.manager)
        self.assertIsNotNone(self.application.onboarding_requested)
        self.assertFalse(self.member_record.enrolled)
        self.assertEqual(m.AuditEvent.objects.get(action="application", reason="Panel approved").previous["status"], "review")
        self.login(self.ambassador)
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_directory_filters_and_paginates_live_members(self):
        for number in range(16):
            workspace(f"pagination-{number}", Role.MEMBER)
        demo = workspace("directory-demo", Role.MEMBER)
        EmailIdentity.objects.filter(pk=demo.identity_id).update(development_only=True)
        m.Invitation.objects.create(email="pending@example.test", scope=Scope.ACADEMY,
                                    invited_by=self.manager, status=m.Invitation.Status.OUTSTANDING)
        self.login(self.manager)
        response = self.client.get("/people/", {"onboarding": "In progress", "sort": "name"})
        self.assertEqual(response.context["page"].paginator.count, 18)
        self.assertContains(response, "onboarding=In+progress&amp;sort=name")
        page = self.client.get("/people/", {"onboarding": "In progress", "sort": "name", "page": 2}).context["page"]
        self.assertEqual(len(page.object_list), 3)
        for query in (self.member_record.reference, self.member.identity.email, "Member Fixture"):
            matches = self.client.get("/people/", {"q": query}).context["page"].object_list
            self.assertEqual([row.pk for row in matches], [self.member_record.pk])
        for params in (
            {"q": "directory-demo"}, {"q": "pending@example.test"}, {"scope": Scope.ECOSYSTEM},
            {"joined_from": (timezone.localdate() + timedelta(days=2)).isoformat()},
            {"onboarding": "Completed"},
        ):
            self.assertEqual(self.client.get("/people/", params).context["page"].paginator.count, 0)
        self.assertEqual(self.client.get("/people/", {"ambassador": self.ambassador.pk})
                         .context["page"].paginator.count, 1)
        self.assertEqual(self.client.get("/people/", {"ambassador": "unassigned"})
                         .context["page"].paginator.count, 17)

    def test_membership_status_controls_only_the_scoped_member_workspace(self):
        academy = self.member
        ecosystem = RoleAssignment.objects.create(identity=academy.identity, role=Role.MEMBER, scope=Scope.ECOSYSTEM)
        ambassador = RoleAssignment.objects.create(identity=academy.identity, role=Role.AMBASSADOR, scope=Scope.ACADEMY)
        member_client = self.client_class()
        member_client.force_login(academy.identity.user)
        self.assertContains(member_client.get("/people/"), "My profile and onboarding")
        self.login(self.readonly)
        self.assertEqual(self.action("member-edit", self.member_record.pk, status=m.MembershipStatus.ON_HOLD).status_code, 403)
        self.login(self.manager)
        data = {"status": m.MembershipStatus.ON_HOLD, "program": self.program.pk, "reason": "Eligibility review"}
        self.assertContains(self.action("member-edit", self.member_record.pk, **data), "Confirm the membership status")
        self.assertEqual(self.action("member-edit", self.member_record.pk, **data, confirm_status="on").status_code, 302)
        detail = self.client.get(reverse("people:member", args=[self.member_record.pk]))
        self.assertContains(detail, "Eligibility review")
        self.assertContains(detail, "Active → On hold")
        for workspace_id, expected in ((academy.pk, 403), (ecosystem.pk, 302), (ambassador.pk, 302)):
            self.assertEqual(member_client.post("/dashboard/workspace/", {"workspace": workspace_id}).status_code, expected)
        data["status"] = m.MembershipStatus.ACTIVE
        self.assertEqual(self.action("member-edit", self.member_record.pk, **data, confirm_status="on").status_code, 302)
        self.assertEqual(member_client.post("/dashboard/workspace/", {"workspace": academy.pk}).status_code, 302)
        academy.identity.user.refresh_from_db()
        self.assertTrue(academy.identity.user.is_active)

    def test_assignment_reassignment_and_termination_preserve_history(self):
        replacement = workspace("replacement", Role.AMBASSADOR)
        outside = workspace("outside-ambassador", Role.AMBASSADOR, Scope.ECOSYSTEM)
        self.login(self.manager)
        self.assertContains(self.action("assign", self.member_record.pk, ambassador=outside.pk,
                                        status=m.SupportStatus.TRACK, active="on"), "Select a valid choice")
        self.assertContains(self.action("assign", self.member_record.pk, ambassador=replacement.pk,
                                        status=m.SupportStatus.TRACK, active="on"), "Enter a reason")
        data = {"ambassador": replacement.pk, "status": m.SupportStatus.TRACK, "active": "on", "reason": "Handoff"}
        self.assertEqual(self.action("assign", self.member_record.pk, **data).status_code, 302)
        self.assertEqual(self.action("assign", self.member_record.pk, **data).status_code, 302)
        current = self.member_record.support_assignments.get(active=True)
        self.assertEqual(current.ambassador, replacement)
        self.assertIsNotNone(current.started_at)
        self.assignment.refresh_from_db()
        self.assertFalse(self.assignment.active)
        self.assertIsNotNone(self.assignment.ended_at)
        self.assertEqual(self.member_record.support_assignments.count(), 2)
        self.login(self.ambassador)
        self.assertEqual(self.client.get(reverse("people:member", args=[self.member_record.pk])).status_code, 404)
        self.assertEqual(self.action("assign", self.member_record.pk, **data).status_code, 403)
        self.login(replacement)
        self.assertContains(self.client.get("/people/"), self.member_record.name)
        self.login(self.member)
        self.assertContains(self.client.get("/people/"), "Replacement Fixture")
        self.login(self.manager)
        self.assertEqual(self.action("assignment-end", current.pk, reason="Support completed", confirm="on").status_code, 302)
        current.refresh_from_db()
        self.assertFalse(current.active)
        self.assertTrue(m.AuditEvent.objects.filter(action="assign", target=self.member_record.pk,
                                                    reason="Support completed", actor=self.manager).exists())

    def test_provisioned_and_expired_roles_cannot_gain_access_by_appointment(self):
        provisioned = RoleAssignment.objects.create(identity=self.member.identity, role=Role.AMBASSADOR,
                                                    scope=Scope.ACADEMY, active=False)
        m.WorkspaceGrant.objects.create(workspace=provisioned, capability=m.Capability.SUPPORT)
        self.login(self.manager)
        data = {"role": Role.AMBASSADOR, "effective": timezone.localdate().isoformat(),
                "reason": "Approved", "responsibility": "Support"}
        self.assertContains(self.action("appoint", self.member_record.pk, **data), "account provisioning")
        self.assertEqual(self.action("appoint", self.other_record.pk, **data).status_code, 302)
        appointment = m.Appointment.objects.get(assignment__identity=self.other.identity)
        appointment.expires_on = timezone.localdate() - timedelta(days=1)
        appointment.save(update_fields=["expires_on"])
        self.assertContains(self.client.get("/people/?tab=appointments&status=expired"), "Expired")
        self.login(self.other)
        self.assertEqual(self.client.post("/dashboard/workspace/", {"workspace": appointment.assignment_id}).status_code, 403)
        self.assertContains(self.client.get("/people/"), "My role appointments")

    def test_members_see_application_status_without_internal_decisions(self):
        self.login(self.manager)
        self.assertEqual(self.action("decision", self.application.pk, status=m.ApplicationStatus.REVIEW,
                                     reason="Confidential reviewer notes", confirm="on").status_code, 302)
        path = reverse("people:record", args=["application", self.application.pk])
        self.assertContains(self.client.get(path), "Confidential reviewer notes")
        self.login(self.member)
        self.assertContains(self.client.get("/people/"), "Under review")
        self.assertNotContains(self.client.get("/people/"), "Confidential reviewer notes")
        self.assertEqual(self.client.get(path).status_code, 403)

