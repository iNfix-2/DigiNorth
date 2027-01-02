from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from config.accounts.models import Role, Scope
from config.people import models as m
from config.people.invitations import prepare_send
from config.test_people import workspace
from config.operations import models as op
from django.utils import timezone


class ApplicationPortalTests(TestCase):
    def setUp(self):
        super().setUp()
        from config.behaviour.features import set_feature
        # The longer form (its switch-off path); test_easystart covers the short one.
        set_feature("short_join", False)

    def apply(self, interests, email="applicant@example.test", participation=None):
        personal = {"full_name":"Ada Musa", "email":email, "phone":"+234 800 1234567",
                    "institution":"KASU","field":"Engineering",
                    "current_status":"__write_in__","current_status_other":"Visiting researcher"}
        self.client.logout()
        with patch("config.people.intake.deliver_email",return_value={"id":"provider-id"}) as mail, self.captureOnCommitCallbacks(execute=True):
            self.client.post("/join/",{**personal,"consent":"on"})
        row = m.ApplicantIntake.objects.get(email=email)
        if row.application_id:
            self.client.force_login(row.identity.user)
            self.assertContains(self.client.get("/dashboard/application/"),"Complete")
            return
        from urllib.parse import urlsplit
        token_path = urlsplit(mail.call_args.args[3].split()[-1]).path
        password = "Fixture-passphrase-94753"
        self.assertEqual(self.client.post(token_path,{"password1":password,"password2":password}).status_code,302)
        self.assertRedirects(self.client.get("/dashboard/"),"/dashboard/application/")
        self.assertEqual(row.confirmed, ["personal"])
        self.assertEqual(row.draft["personal"]["current_status"], "Visiting researcher")
        def submit(step, data):
            response = self.client.post(reverse("portal-step", args=[step]), data)
            sequence = ["interests"] + [key for key, label in (("idea", "Idea development"), ("skills", "Skills development")) if label in interests] + ["commitment", "review"]
            destination = reverse("portal-received") if step == "review" else reverse("portal-step", args=[sequence[sequence.index(step) + 1]])
            self.assertRedirects(response, destination)
            self.assertNotContains(self.client.get(destination), "Member sign in")
        submit("interests", {"interests":interests})
        if "Idea development" in interests:
            submit("idea", {"title":"Irrigation","category":"Agriculture","problem":"Water supply",
                            "solution":"Sensors","stage":"Prototype","audience":"Farmers","importance":"Water use",
                            "difference":"Local data","support":["Market research"],"team":1,"collaboration":"Yes","start":"Now"})
        if "Skills development" in interests:
            submit("skills", {"topics":["Web development"],"level":"Complete beginner","motivation":"Build tools",
                              "built":"None yet","tools":"None yet","teamwork":"None yet","portfolio":"None",
                              "programme":"None yet","build":"Website","solve":"Irrigation","six_months":"Prototype",
                              "practice":["Build a portfolio"]})
        submit("commitment", {"motivation":"Collaborate","hours":4,"availability":"Flexible","mode":"Hybrid",
                              "processing":True,"guidelines":True,"updates":"no","goals":"Build","contribution":"Testing",
                              "activities":["Community events"],"beginner_support":"Guidance", **(participation or {})})
        self.assertContains(self.client.get("/join/apply/review/"),"Ada Musa")
        submit("review", {"attachment":SimpleUploadedFile("idea.pdf",b"%PDF-1.4\n%%EOF")} if "Idea development" in interests else {})

    def test_pathways_and_duplicate(self):
        for i, interests in enumerate((["Idea development"],["Skills development"],["Practical projects"])):
            email = f"person{i}@example.test"
            self.apply(interests,email)
            self.apply(interests,email)
            app = m.PortalApplication.objects.get(email=email)
            self.assertEqual((app.country, app.state, app.city), ("", "", ""))
            self.assertEqual(hasattr(app,"idea"),"Idea development" in interests)
            self.assertEqual(hasattr(app,"skills"),"Skills development" in interests)
            self.assertIsNone(app.member_id)

    def test_public_home_shows_every_pathway_and_retires_an_event_after_it_ends(self):
        from datetime import timedelta
        starts = timezone.now() + timedelta(hours=1)
        event = op.Meeting.objects.create(scope=Scope.ECOSYSTEM, created_by=workspace("host", Role.MANAGEMENT, Scope.ECOSYSTEM),
                                          title="Behind the Click", purpose="What happens when you use a website?", homepage=True,
                                          meeting_type="workshop", starts=starts, ends=starts + timedelta(hours=1))
        response = self.client.get("/")
        for pathway in ("I'm new to technology", "I want practical experience", "I have an idea to develop",
                        "I want to investigate or test something", "I can contribute or mentor"):
            self.assertContains(response, f"<h3>{pathway}</h3>", html=True)
        self.assertContains(response, 'class="cover-next"')
        self.assertContains(response, "Upcoming workshop")
        op.Meeting.objects.filter(pk=event.pk).update(starts=starts - timedelta(days=1), ends=starts - timedelta(hours=23))
        response = self.client.get("/")
        self.assertNotContains(response, 'class="cover-next"')
        self.assertNotContains(response, "Upcoming workshop")
        self.assertContains(response, "Behind the Click")

    def test_public_home_and_specialist_application(self):
        self.assertContains(self.client.get("/"), "From a question to a field test")
        self.assertContains(self.client.get("/join/"), "Email my account link")
        self.apply(["Pilot projects", "Research", "Mentor others", "Skills development"], participation={
            "pilot_projects": "Measure irrigation coverage", "research": "Compare soil moisture readings",
            "mentor_others": "Support field teams", "beginner_support": "Learning software",
            "experienced_contributor": "Irrelevant answer",
        })
        answers = m.PortalApplication.objects.get().commitment.participation
        self.assertEqual(set(answers), {"Pilot projects","Research","Mentor others","Beginner support"})

    def test_review_onboard_and_private_access(self):
        manager = workspace("reviewer",Role.MANAGEMENT,Scope.ECOSYSTEM)
        for capability in (m.Capability.REVIEW,m.Capability.INVITE,m.Capability.WORK,m.Capability.MEMBERS):
            m.WorkspaceGrant.objects.create(workspace=manager,capability=capability)
        with patch("config.people.portal.deliver_email",side_effect=RuntimeError()), self.captureOnCommitCallbacks(execute=True):
            self.apply(["Idea development","Skills development"])
        app = m.PortalApplication.objects.get()
        self.assertTrue(app.events.get().email_pending)
        detail = reverse("portal-detail",args=[app.pk])
        attachment = reverse("portal-attachment",args=[app.pk])
        self.assertEqual(self.client.get(attachment).status_code,403)
        self.client.force_login(manager.identity.user)
        self.assertContains(self.client.get(reverse("portal-queue")+"?skill=Web"),"Ada Musa")
        self.assertContains(self.client.get(detail),"Irrigation")
        self.assertContains(self.client.get(detail),"Visiting researcher")
        self.assertFalse(app.commitment.updates)
        self.assertEqual(self.client.get(attachment).status_code,200)
        for status in ("Shortlisted","Invited","Onboarded"):
            self.assertRedirects(self.client.post(detail,{"status":status,"note":"Reviewed","reviewer":manager.pk}),detail)
        app.refresh_from_db()
        self.assertEqual(app.status,"Onboarded")
        self.assertEqual(app.member.identity.profile.skills,"Web development")
        self.assertEqual(app.member.identity.assignments.get().role,Role.MEMBER)
        self.client.force_login(app.member.identity.user)
        self.assertEqual(self.client.get(attachment).status_code,403)
        self.client.force_login(manager.identity.user)
        self.assertContains(self.client.get(detail),"0 reviewed completions")
        stage = op.ProjectStage.objects.create(scope=Scope.ECOSYSTEM, name="Prototype", position=100)
        project = op.Project.objects.create(title="Irrigation",stage=stage,lead=manager,created_by=manager,scope=Scope.ECOSYSTEM)
        assignee = app.member.identity.assignments.get()
        task = op.Task.objects.create(title="Sensor prototype", project=project, assignee=assignee,
                                      created_by=manager,scope=Scope.ECOSYSTEM)
        self.assertContains(self.client.get(detail),"1 assigned tasks · 0 reviewed completions")
        submission = op.Submission.objects.create(task=task,author=assignee,version=1,notes="Prototype tested",
                                                   link="https://example.test/prototype")
        for _ in range(2):
            op.WorkReview.objects.create(submission=submission,reviewer=manager,status=op.Task.Status.APPROVED)
        task.status, task.completed = op.Task.Status.APPROVED, timezone.now()
        task.save()
        self.assertContains(self.client.get(detail),"1 reviewed completions")
        task.status = op.Task.Status.REVISION
        task.save()
        self.assertContains(self.client.get(detail),"0 reviewed completions")

    def review_team(self):
        manager = workspace("reviewer", Role.MANAGEMENT, Scope.ECOSYSTEM)
        m.WorkspaceGrant.objects.create(workspace=manager, capability=m.Capability.REVIEW)
        return manager

    def test_application_notice_opens_the_application(self):
        manager = self.review_team()
        with patch("config.people.portal.deliver_email", return_value={"id": "x"}):
            self.apply(["Skills development"])
        app, notice = m.PortalApplication.objects.get(), op.Notice.objects.get(workspace=manager)
        self.client.force_login(manager.identity.user)
        self.assertContains(self.client.get("/notifications/"), "New public application")
        self.assertRedirects(self.client.post(reverse("operations:notice", args=[notice.pk])), reverse("portal-detail", args=[app.pk]))

    def test_reviewer_is_chosen_by_name_and_the_next_application_follows(self):
        manager = self.review_team()
        with patch("config.people.portal.deliver_email", return_value={"id": "x"}):
            for number in (1, 2):
                self.apply(["Skills development"], f"person{number}@example.test")
        first, second = m.PortalApplication.objects.order_by("pk")
        self.client.force_login(manager.identity.user)
        page = self.client.get(reverse("portal-queue"))
        self.assertEqual((page.context["waiting"], page.context["oldest"]), (2, first))
        detail = reverse("portal-detail", args=[first.pk])
        self.assertContains(self.client.get(detail), f'<option value="{manager.pk}">Reviewer Fixture</option>', html=True)
        review = {"status": "Under Review", "note": "Reading it now", "reviewer": manager.pk, "next": "1"}
        self.assertRedirects(self.client.post(detail, review), reverse("portal-detail", args=[second.pk]))
        self.assertContains(self.client.get(detail), "Reviewer: Reviewer Fixture")
        listed = self.client.get(reverse("portal-queue"), {"stage": "submitted", "status": "Under Review"})
        self.assertEqual([row["url"] for row in listed.context["rows"]], [detail])

    def test_follow_up_on_someone_still_filling_in(self):
        manager = self.review_team()
        intake = m.ApplicantIntake.objects.create(name="Bala Umar", email="bala@example.test", draft={"personal": {"phone": "08012345678"}})
        page = reverse("registration-activity", args=[intake.reference])
        self.assertEqual(self.client.get(page).status_code, 302)
        self.client.force_login(manager.identity.user)
        self.assertContains(self.client.get(reverse("portal-queue"), {"stage": "started"}), "Bala Umar")
        self.assertContains(self.client.get(page), "tel:08012345678")
        self.assertRedirects(self.client.post(page, {"reviewer": manager.pk, "follow_up": "2030-01-15"}), page)
        intake.refresh_from_db()
        self.assertEqual((intake.reviewer, str(intake.follow_up)), (manager, "2030-01-15"))

    def test_account_links_that_stopped_working_offer_a_new_one(self):
        from django.core import signing
        row = m.ApplicantIntake.objects.create(email="late@example.test", name="Late Person", invite_version=2)
        def link(version):
            return reverse("intake-activate", args=[signing.Signer(salt="applicant-activation").sign_object([str(row.reference), version])])
        self.assertContains(self.client.get(link(2)), "Create your DigiNorth account")
        for address, reason, status in (("/join/account/cut-short/", "Part of it may be missing", 400), (link(1), "A newer link was sent", 404)):
            response = self.client.get(address)
            self.assertContains(response, reason, status_code=status)
            self.assertContains(response, "Get a new link", status_code=status)
        row.requested = timezone.now() - timezone.timedelta(days=8)
        row.save(update_fields=["requested"])
        self.assertContains(self.client.get(link(2)), "Account links work for seven days", status_code=400)

    def test_one_address_cannot_be_sent_endless_links(self):
        details = {"full_name":"Ada Musa","phone":"+234 800 1234567","institution":"KASU","field":"Engineering",
                   "current_status":"__write_in__","current_status_other":"Visiting researcher","consent":"on"}
        with patch("config.people.intake.deliver_email", return_value={"id":"provider-id"}):
            statuses = [self.client.post("/join/", {**details, "email":"ada@example.test"}).status_code for _ in range(6)]
            self.assertEqual(statuses, [302] * 5 + [429])
            self.assertEqual(self.client.post("/join/", {**details, "email":"musa@example.test"}).status_code, 302)

    def test_a_busy_moment_keeps_what_was_typed(self):
        with patch("config.people.intake._take_attempt", return_value=False):
            response = self.client.post("/join/", {"full_name":"Ada Musa","email":"ada@example.test","phone":"+234 800 1234567",
                "institution":"KASU","field":"Engineering","current_status":"__write_in__","current_status_other":"Visiting researcher","consent":"on"})
        self.assertContains(response, "Your answers are still here", status_code=429)
        self.assertContains(response, "Ada Musa", status_code=429)
        self.assertFalse(m.ApplicantIntake.objects.exists())

    def test_invalid_and_skipped_steps(self):
        from config.people.portal_forms import PersonalForm
        form = PersonalForm({"current_status":"__write_in__"})
        self.assertFalse(form.is_valid())
        self.assertIn("current_status_other", form.errors)
        self.assertIn("institution", form.errors)
        self.assertNotIn("whatsapp", form.errors)
        self.assertRedirects(self.client.get("/join/apply/review/"),"/login/?next=/join/apply/review/")
        self.assertContains(self.client.post("/join/apply/",{}),"This field is required")
        self.assertFalse(m.PortalApplication.objects.exists())

    def test_old_draft_requires_reconfirmation(self):
        session = self.client.session
        session["portal_draft"] = {"personal":{"full_name":"Existing applicant"},
                                  "interests":{"interests":["Collaboration"]},"commitment":{}}
        session.save()
        self.assertRedirects(self.client.post("/join/apply/review/"), "/login/?next=/join/apply/review/")
        self.assertFalse(m.PortalApplication.objects.exists())
