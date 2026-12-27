from datetime import date, timedelta
import base64
import hashlib
import hmac
import json

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.contrib.staticfiles import finders
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .forms import EventRegistrationForm, GalleryImageForm, FestivalRegistrationForm
from .models import (
    BlogPost,
    Enquiry,
    Event,
    EventSection,
    EventRegistration,
    JoinSubmission,
    LeadershipMember,
    Project,
    ProjectUpdate,
    FestivalRegistration,
    HackathonInvitation,
    HackathonIdeaSubmission,
    HackathonReview,
    ActivityLog,
    Announcement,
    CommunityRegistration,
    EmailCampaign,
    EmailCampaignRecipient,
    EmailMessage,
    EmailSuppression,
    EmailEvent,
)
from .services.email import EmailService



class PublicPageTests(TestCase):
    def test_core_public_pages_render(self):
        names = [
            "home", "ecosystem", "community", "academy", "buildlab", "projects",
            "updates", "events", "stories", "gallery", "about", "leadership", "join", "privacy",
        ]
        for name in names:
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(f"pages:{name}")).status_code, 200)

    def test_footer_branding_year_and_no_anonymous_dashboard_link(self):
        response = self.client.get(reverse("pages:home"))
        self.assertContains(response, "DigiNorth is powered by <strong>Digi02 Tech Systems</strong> and <strong>Nethawk Solutions Limited</strong>.", html=True)
        self.assertContains(response, str(timezone.localdate().year))
        self.assertNotContains(response, "Open Dashboard")
        self.assertNotContains(response, 'href="#"')

    def test_public_motion_assets_and_accessible_controls_are_present(self):
        response = self.client.get(reverse("pages:home"))
        self.assertContains(response, "css/motion.css")
        self.assertContains(response, 'js/motion.js" defer')
        self.assertContains(response, 'data-scroll-progress')
        self.assertContains(response, 'data-scroll-top aria-label="Scroll to top"')
        with open("static/css/motion.css", encoding="utf-8") as stylesheet:
            css = stylesheet.read()
        self.assertIn("prefers-reduced-motion:reduce", css)
        self.assertIn("--motion-duration-base", css)
        with open("static/js/motion.js", encoding="utf-8") as script:
            source = script.read()
        self.assertIn("IntersectionObserver", source)
        self.assertNotIn("gsap", source.lower())

    def test_sponsor_uses_dedicated_workflow(self):
        response = self.client.get(reverse("pages:sponsor"))
        self.assertRedirects(response, reverse("pages:enquiry", kwargs={"enquiry_type": "sponsor"}), status_code=301)
        response = self.client.post(
            reverse("pages:enquiry", kwargs={"enquiry_type": "sponsor"}),
            {"full_name": "Partner Contact", "organisation": "Example Org", "email": "partner@example.com", "phone": "08012345678", "message": "We would like to discuss support.", "consent": "on"},
        )
        self.assertRedirects(response, reverse("pages:enquiry", kwargs={"enquiry_type": "sponsor"}))
        self.assertEqual(Enquiry.objects.get().enquiry_type, "sponsor")

    def test_robots_and_sitemap(self):
        self.assertContains(self.client.get(reverse("pages:robots")), "Disallow: /dashboard/")
        self.assertContains(self.client.get(reverse("pages:sitemap")), "<urlset", status_code=200)


class JoinSubmissionTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_join_saves_nigerian_contact_and_location(self):
        response = self.client.post(reverse("pages:join"), {"full_name": "Ada Okafor", "phone": "0801 234 5678", "email": "ada@example.com", "state": "Lagos", "city": "Ikeja", "tech_skill": "Frontend", "is_new_to_tech": "yes", "learning_goal": "React", "consent": "true"})
        self.assertRedirects(response, reverse("pages:join"))
        self.assertEqual(JoinSubmission.objects.get().phone, "+2348012345678")

    def test_join_rejects_city_outside_selected_state(self):
        response = self.client.post(reverse("pages:join"), {"full_name": "Ada Okafor", "phone": "+2348012345678", "email": "ada@example.com", "state": "Lagos", "city": "Kano", "tech_skill": "Frontend", "is_new_to_tech": "yes", "learning_goal": "React", "consent": "true"})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(JoinSubmission.objects.exists())
        self.assertFormError(response.context["form"], "city", "Select a city in the chosen state.")

    def test_duplicate_active_application_is_rejected(self):
        JoinSubmission.objects.create(full_name="Ada", phone="+2348012345678", email="ada@example.com", state="Lagos", city="Ikeja", consent=True)
        response = self.client.post(reverse("pages:join"), {"full_name": "Ada Again", "phone": "08012345679", "email": "ADA@example.com", "state": "Lagos", "city": "Ikeja", "tech_skill": "Data", "is_new_to_tech": "no", "learning_goal": "Build", "consent": "true"})
        self.assertEqual(JoinSubmission.objects.count(), 1)
        self.assertFormError(response.context["form"], "email", "An active community application already exists for this email address.")

    def test_honeypot_rejects_bot_submission(self):
        response = self.client.post(reverse("pages:join"), {"full_name": "Bot", "phone": "08012345678", "email": "bot@example.com", "state": "Lagos", "city": "Ikeja", "tech_skill": "Spam", "is_new_to_tech": "no", "learning_goal": "Spam", "consent": "true", "website": "https://spam.example"})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(JoinSubmission.objects.exists())

    def test_public_form_is_rate_limited(self):
        for _ in range(6):
            self.assertEqual(self.client.post(reverse("pages:join"), {}).status_code, 200)
        self.assertEqual(self.client.post(reverse("pages:join"), {}).status_code, 429)


class SlugAndPublicationTests(TestCase):
    def test_duplicate_and_empty_slugs_are_safe(self):
        first = Project.objects.create(title="Same title", summary="One", problem_statement="Problem")
        second = Project.objects.create(title="Same title", summary="Two", problem_statement="Problem")
        third = Project.objects.create(title="!!!", summary="Three", problem_statement="Problem")
        fourth = Project.objects.create(title="!!!", summary="Four", problem_statement="Problem")
        unicode_project = Project.objects.create(title="Arewa Ƙirƙira", summary="Five", problem_statement="Problem")
        self.assertEqual((first.slug, second.slug), ("same-title", "same-title-2"))
        self.assertEqual((third.slug, fourth.slug), ("untitled", "untitled-2"))
        self.assertTrue(unicode_project.slug)

    def test_manual_slug_is_stable(self):
        project = Project.objects.create(title="Project", slug="chosen-slug", summary="Summary", problem_statement="Problem")
        project.title = "Renamed"; project.save(); project.refresh_from_db()
        self.assertEqual(project.slug, "chosen-slug")

    def test_only_public_projects_and_updates_are_visible(self):
        public = Project.objects.create(title="Public project", summary="Visible summary", problem_statement="Problem", is_published=True)
        Project.objects.create(title="Draft project", summary="Private summary", problem_statement="Problem", is_published=False)
        ProjectUpdate.objects.create(title="Published update", summary="Visible update", project=public, status="published", published_at=timezone.now())
        ProjectUpdate.objects.create(title="Submitted update", summary="Private update", project=public, status="submitted")
        project_page = self.client.get(reverse("pages:projects"))
        update_page = self.client.get(reverse("pages:updates"))
        self.assertContains(project_page, "Public project"); self.assertNotContains(project_page, "Draft project")
        self.assertContains(update_page, "Published update"); self.assertNotContains(update_page, "Submitted update")

    def test_draft_and_scheduled_stories_are_private(self):
        BlogPost.objects.create(title="Public story", body="Public body", status="published", is_published=True, published_at=timezone.now() - timedelta(hours=1))
        BlogPost.objects.create(title="Draft story", body="Draft body", status="draft", is_published=False)
        BlogPost.objects.create(title="Future story", body="Future body", status="published", is_published=True, published_at=timezone.now() + timedelta(days=1))
        response = self.client.get(reverse("pages:stories"))
        self.assertContains(response, "Public story"); self.assertNotContains(response, "Draft story"); self.assertNotContains(response, "Future story")


class EventTests(TestCase):
    def setUp(self):
        cache.clear()
        self.event = Event.objects.create(title="Known-month event", summary="Summary", display_date_label="October 2026", date_is_tba=True, status="published", is_published=True, capacity=1, allow_waitlist=True)

    def payload(self, email="person@example.com", phone="08012345678"):
        return {"full_name": "Test Person", "email": email, "phone": phone, "note": "", "privacy_consent": "on"}

    def test_month_only_date_is_displayed_without_invented_day(self):
        response = self.client.get(reverse("pages:event_detail", kwargs={"slug": self.event.slug}))
        self.assertContains(response, "October 2026")
        self.assertNotContains(response, "1 October 2026")

    def test_events_page_separates_upcoming_and_past_records(self):
        upcoming = Event.objects.create(
            title="Upcoming dated event",
            summary="Upcoming summary",
            start_date=timezone.localdate() + timedelta(days=2),
            status="published",
            is_published=True,
        )
        past = Event.objects.create(
            title="Past dated event",
            summary="Past summary",
            start_date=timezone.localdate() - timedelta(days=2),
            status="published",
            is_published=True,
        )
        response = self.client.get(reverse("pages:events"))
        self.assertIn(self.event, response.context["upcoming_events"])
        self.assertIn(upcoming, response.context["upcoming_events"])
        self.assertNotIn(past, response.context["upcoming_events"])
        self.assertIn(past, response.context["past_events"])
        self.assertNotIn(upcoming, response.context["past_events"])

    def test_only_published_event_sections_render(self):
        EventSection.objects.create(event=self.event, section_type="tracks", heading="Confirmed tracks", body="Approved programme", is_published=True)
        EventSection.objects.create(event=self.event, section_type="prizes", heading="Draft prizes", body="Unconfirmed information", is_published=False)
        response = self.client.get(reverse("pages:event_detail", kwargs={"slug": self.event.slug}))
        self.assertContains(response, "Confirmed tracks")
        self.assertNotContains(response, "Draft prizes")

    def test_registration_duplicate_and_waitlist(self):
        first = EventRegistrationForm(self.payload(), event=self.event)
        self.assertTrue(first.is_valid(), first.errors); first.save()
        duplicate = EventRegistrationForm(self.payload(email="PERSON@example.com", phone="08099999999"), event=self.event)
        self.assertFalse(duplicate.is_valid())
        second = EventRegistrationForm(self.payload(email="second@example.com", phone="08022222222"), event=self.event)
        self.assertTrue(second.is_valid(), second.errors)
        registration = second.save()
        self.assertEqual(registration.status, "waitlist")

    def test_registration_success_has_reference(self):
        response = self.client.post(reverse("pages:event_register", kwargs={"slug": self.event.slug}), self.payload())
        self.assertEqual(response.status_code, 302)
        response = self.client.get(reverse("pages:event_registration_success", kwargs={"slug": self.event.slug}))
        self.assertContains(response, EventRegistration.objects.get().reference)

    def test_capacity_without_waitlist_closes_registration(self):
        form = EventRegistrationForm(self.payload(), event=self.event)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        self.event.allow_waitlist = False
        self.event.save(update_fields=["allow_waitlist"])
        response = self.client.post(
            reverse("pages:event_register", kwargs={"slug": self.event.slug}),
            self.payload(email="second@example.com", phone="08022222222"),
        )
        self.assertRedirects(response, reverse("pages:event_detail", kwargs={"slug": self.event.slug}))
        self.assertEqual(EventRegistration.objects.count(), 1)


class DashboardSecurityTests(TestCase):
    def setUp(self):
        self.event = Event.objects.create(title="Event to archive", summary="Summary", start_date=date(2026, 10, 1))
        User = get_user_model()
        self.nonstaff = User.objects.create_user("member", password="safe-test-password")
        self.staff = User.objects.create_user("staff", password="safe-test-password", is_staff=True)
        self.superuser = User.objects.create_superuser("admin", "admin@example.com", "safe-test-password")

    def test_dashboard_access_boundaries(self):
        url = reverse("pages:dashboard_home")
        self.assertRedirects(self.client.get(url), f"{reverse('pages:dashboard_login')}?next={url}")
        self.client.force_login(self.nonstaff)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, f"{reverse('pages:dashboard_login')}?next={url}")
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_command_centre_logout_uses_post_and_ends_session(self):
        self.client.force_login(self.staff)
        overview_url = reverse("pages:dashboard_command_overview")
        logout_url = reverse("pages:dashboard_logout")

        response = self.client.get(overview_url)
        self.assertContains(response, f'method="post" action="{logout_url}"')

        self.assertEqual(self.client.get(logout_url).status_code, 405)
        self.assertEqual(self.client.get(overview_url).status_code, 200)

        response = self.client.post(logout_url)
        self.assertRedirects(response, reverse("pages:home"))
        self.assertRedirects(
            self.client.get(overview_url),
            f"{reverse('pages:dashboard_login')}?next={overview_url}",
        )

    def test_get_cannot_delete_and_unpermitted_staff_cannot_post(self):
        url = reverse("pages:dashboard_event_delete", kwargs={"pk": self.event.pk})
        self.client.force_login(self.superuser)
        self.assertEqual(self.client.get(url).status_code, 405)
        self.event.refresh_from_db(); self.assertNotEqual(self.event.status, "archived")
        self.client.force_login(self.staff)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.event.refresh_from_db(); self.assertNotEqual(self.event.status, "archived")

    def test_authorised_post_archives_instead_of_deleting(self):
        self.client.force_login(self.superuser)
        response = self.client.post(reverse("pages:dashboard_event_delete", kwargs={"pk": self.event.pk}))
        self.assertRedirects(response, reverse("pages:dashboard_events"))
        self.event.refresh_from_db()
        self.assertEqual(self.event.status, "archived")
        self.assertFalse(self.event.is_published)

    def test_delete_post_requires_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.superuser)
        response = client.post(reverse("pages:dashboard_event_delete", kwargs={"pk": self.event.pk}))
        self.assertEqual(response.status_code, 403)
        self.event.refresh_from_db(); self.assertNotEqual(self.event.status, "archived")

    def test_staff_route_enforces_model_permission(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse("pages:dashboard_events")).status_code, 403)
        self.staff.user_permissions.add(Permission.objects.get(codename="view_event"))
        self.assertEqual(self.client.get(reverse("pages:dashboard_events")).status_code, 200)


class LeadershipTests(TestCase):
    def setUp(self):
        cache.clear()
        self.john = LeadershipMember.objects.create(full_name="John Okojere", role="Ecosystem Lead", ecosystem_area="Ecosystem strategy", portrait_static_path="images/optimized/leadership-john.webp", portrait_alt_text="John Okojere, Ecosystem Lead", display_order=1, is_featured=True, is_published=True)
        self.abraham = LeadershipMember.objects.create(full_name="Abraham Salifu", role="Community Lead", ecosystem_area="Community building", display_order=2, is_featured=True, is_published=True)
        LeadershipMember.objects.create(full_name="Private Person", role="Private", ecosystem_area="Internal", is_featured=True, is_published=False)

    def test_public_leadership_only_shows_published_profiles(self):
        response = self.client.get(reverse("pages:leadership"))
        self.assertContains(response, "John Okojere")
        self.assertContains(response, "Abraham Salifu")
        self.assertNotContains(response, "Private Person")
        self.assertContains(response, "John Okojere, Ecosystem Lead")

    def test_home_uses_local_optimized_image_and_lazy_below_fold_images(self):
        response = self.client.get(reverse("pages:home"))
        self.assertContains(response, "optimized/community-hero.webp")
        self.assertContains(response, 'fetchpriority="high"')
        self.assertContains(response, 'loading="lazy"')
        self.assertContains(response, "leadership-john.webp")
        self.assertContains(response, "AS")


class UploadValidationTests(TestCase):
    def test_executable_and_malformed_images_are_rejected(self):
        executable = GalleryImageForm(
            {"title": "Unsafe", "image_alt": "Unsafe upload", "category": "all", "sort_order": 0},
            {"image": SimpleUploadedFile("payload.php", b"<?php echo 'unsafe'; ?>")},
        )
        malformed = GalleryImageForm(
            {"title": "Broken", "image_alt": "Broken upload", "category": "all", "sort_order": 0},
            {"image": SimpleUploadedFile("broken.png", b"not an image", content_type="image/png")},
        )
        self.assertFalse(executable.is_valid())
        self.assertFalse(malformed.is_valid())


class FestivalRegistrationTests(TestCase):
    def setUp(self):
        cache.clear()
        User = get_user_model()
        self.staff = User.objects.create_user("staff2", password="safe-test-password", is_staff=True)

    def test_festival_register_get_and_post(self):
        response = self.client.get(reverse("pages:festival_register"))
        self.assertEqual(response.status_code, 200)

        # Successful submission with Hackathon = Yes
        # This should trigger send_mail
        from django.core import mail
        mail.outbox = []
        
        payload = {
            "full_name": "Test Registrant",
            "phone": "08012345678",
            "email": "registrant@example.com",
            "state": "Kano",
            "city": "Kano",
            "tech_skill": "Backend developer",
            "interested_in_hackathon": "yes",
            "consent": "true",
        }
        
        response = self.client.post(reverse("pages:festival_register"), payload)
        self.assertRedirects(response, reverse("pages:home"))
        
        # Verify saved object
        reg = FestivalRegistration.objects.get(email="registrant@example.com")
        self.assertEqual(reg.phone, "+2348012345678")
        self.assertEqual(reg.interested_in_hackathon, "yes")
        self.assertEqual(reg.status, "new")
        
        # Verify email sent to admin
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("[DigiNorth Festival] New Hackathon Registration", mail.outbox[0].subject)

    def test_dashboard_approval_flow(self):
        reg = FestivalRegistration.objects.create(
            full_name="Selected Person",
            phone="+2348012345678",
            email="selected@example.com",
            state="Kano",
            city="Kano",
            interested_in_hackathon="yes",
            status="new",
        )
        
        # Anonymous cannot approve
        approve_url = reverse("pages:dashboard_festival_approve", kwargs={"pk": reg.pk})
        response = self.client.post(approve_url)
        self.assertEqual(response.status_code, 302) # Redirect to login
        
        # Staff can approve
        self.client.force_login(self.staff)
        from django.core import mail
        mail.outbox = []
        
        response = self.client.post(approve_url)
        self.assertRedirects(response, reverse("pages:dashboard_festival"))
        
        reg.refresh_from_db()
        self.assertEqual(reg.status, "approved")
        self.assertTrue(reg.email_sent)
        
        # Check congrats email
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["selected@example.com"])
        self.assertIn("Congratulations", mail.outbox[0].subject)
        
        # Test reject flow
        reg.status = "new"
        reg.save()
        reject_url = reverse("pages:dashboard_festival_reject", kwargs={"pk": reg.pk})
        response = self.client.post(reject_url)
        self.assertRedirects(response, reverse("pages:dashboard_festival"))
        reg.refresh_from_db()
        self.assertEqual(reg.status, "declined")


class CommandCenterTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.staff = User.objects.create_user(
            username="staff_admin",
            email="staff@example.com",
            password="Password123!",
            is_staff=True,
        )

    def test_command_overview_requires_staff(self):
        url = reverse("pages:dashboard_command_overview")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)

        self.client.force_login(self.staff)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "dashboard/command_overview.html")

    def test_command_overview_does_not_invent_conversion_when_previous_stage_is_zero(self):
        self.client.force_login(self.staff)
        CommunityRegistration.objects.create(full_name="Member One", email="mem1@example.com", hackathon_interest=True, rules_agreement=True)
        response = self.client.get(reverse("pages:dashboard_command_overview"))
        self.assertEqual(response.status_code, 200)
        submissions_stage = next(stage for stage in response.context["pipeline"] if stage["stage"] == "Hackathon Submissions")
        self.assertEqual(submissions_stage["count"], 0)
        self.assertEqual(submissions_stage["pct"], 0)

    def test_command_settings_post_never_claims_unpersisted_changes_were_saved(self):
        self.client.force_login(self.staff)
        response = self.client.post(
            reverse("pages:dashboard_command_settings"),
            {"event_name": "Unpersisted Event"},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No changes were saved")
        self.assertNotContains(response, "Settings updated successfully")

    def test_command_community_and_send_invite(self):
        self.client.force_login(self.staff)
        reg = CommunityRegistration.objects.create(
            full_name="Emmanuel Test",
            email="emmanuel.test@example.com",
            location="Lagos, Nigeria",
            hackathon_interest=True,
            rules_agreement=True,
        )
        url = reverse("pages:dashboard_command_community")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

        invite_url = reverse("pages:dashboard_command_send_invite", kwargs={"pk": reg.pk})
        response = self.client.post(invite_url)
        self.assertEqual(response.status_code, 302)
        
        self.assertTrue(HackathonInvitation.objects.filter(email="emmanuel.test@example.com").exists())

    def test_command_hackathon_submission_and_review(self):
        self.client.force_login(self.staff)
        sub = HackathonIdeaSubmission.objects.create(
            full_name="Team Eco",
            email="eco@example.com",
            phone="+2348022223333",
            location="Kano",
            idea_title="GreenPulse Test",
            one_sentence_description="Solar prediction",
            problem_solved="Blackouts",
            proposed_solution="AI prediction",
            main_features="IoT",
            differentiation="Open hardware",
            category="Fintech",
            target_beneficiaries="Farmers",
            top_tasks="Deploy",
            challenges_risks="None",
            status="submitted"
        )

        # Test status update
        status_url = reverse("pages:dashboard_command_update_submission_status", kwargs={"pk": sub.pk})
        response = self.client.post(status_url, {"status": "shortlisted", "assigned_judge": "Dr. Covenant"})
        self.assertEqual(response.status_code, 302)
        sub.refresh_from_db()
        self.assertEqual(sub.status, "shortlisted")
        self.assertEqual(sub.assigned_judge, "Dr. Covenant")

        # Test review scoring
        review_url = reverse("pages:dashboard_command_add_review", kwargs={"pk": sub.pk})
        response = self.client.post(review_url, {
            "score_innovation": "5",
            "score_technical": "5",
            "score_impact": "5",
            "score_design": "5",
            "score_presentation": "5",
            "comments": "Superb product!"
        })
        self.assertEqual(response.status_code, 302)
        sub.refresh_from_db()
        self.assertEqual(sub.score, 100.0)

    def test_command_export_csv(self):
        self.client.force_login(self.staff)
        CommunityRegistration.objects.create(full_name="CSV Member", email="csv@example.com", location="Kano", tech_areas="AI", hackathon_interest=True, rules_agreement=True)
        url = reverse("pages:dashboard_command_export_csv", kwargs={"export_type": "community"})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/csv")
        self.assertContains(response, "CSV Member")


class CommunityHackathonFlowTests(TestCase):
    def community_payload(self, **overrides):
        payload = {
            "full_name": "Ada Example", "preferred_name": "Ada", "email": "ada.flow@example.com",
            "location": "Kano, Nigeria", "links": ["https://linkedin.example/ada", "https://github.example/ada"],
            "participant_type": "Student", "tech_areas": ["Web development", "Artificial intelligence or machine learning"],
            "tools_languages": "Python, Django", "tech_experience": "Intermediate", "years_in_tech": "1–2 years",
            "current_project": "Community portal", "proud_achievement": "Built a prototype",
            "reasons_joining": ["Find mentors", "Collaborate on projects"], "goals": "Build a useful product",
            "learning_topics": "Cloud architecture", "activities": ["Hackathons", "Study groups"],
            "learning_format": ["Virtual meetings", "Group projects"], "contributions": ["Mentoring others"],
            "teaching_interest": "Yes", "teaching_topic": "Python", "opportunities": ["A mentor"],
            "valuable_expectations": "Practical collaboration and trusted peers", "participation_frequency": "Twice a month",
            "announcement_consent": "on", "rules_agreement": "on", "additional_info": "Available weekends",
            "hackathon_interest": "Yes", "hackathon_areas": ["Software Development", "Other"], "hackathon_other": "Robotics",
        }
        payload.update(overrides)
        return payload

    def hackathon_payload(self, **overrides):
        payload = {
            "full_name": "Ada Example", "email": "ada.flow@example.com", "phone": "+2348012345678", "location": "Kano, Nigeria",
            "submission_type": "Individual", "roles": ["Frontend developer", "Other"], "role_other": "Researcher",
            "experience_level": "Intermediate", "need_team_members": "No", "looking_for_skills": "",
            "idea_title": "Farm Insight", "one_sentence_description": "Market intelligence for farmers", "problem_solved": "Price uncertainty",
            "who_experiences_problem": "Smallholder farmers", "current_handling": "Word of mouth", "proposed_solution": "Offline market data",
            "main_features": "SMS alerts", "differentiation": "Local language support", "category": "Other", "category_other": "Agriculture",
            "target_beneficiaries": "Farmers", "impact": "Improved farmer incomes", "top_tasks": ["Research", "Prototype", "Pilot"],
            "supporting_materials_types": ["None"], "supporting_materials_link": "",
            "worked_on_before": "No", "current_stage": "Concept", "can_attend_full_period": "Yes", "willing_to_present": "Yes",
            "agree_review": "on", "agree_rules": "on", "additional_notes": "Accessibility needs: none",
        }
        payload.update(overrides)
        return payload

    def test_public_forms_share_accessible_persistent_theme_system(self):
        invitation = HackathonInvitation.objects.create(
            full_name="Theme Tester",
            email="theme.tester@example.com",
        )
        responses = [
            self.client.get(reverse("pages:community_register")),
            self.client.get(reverse("pages:hackathon_submit_token", kwargs={"token": invitation.token})),
        ]

        for response in responses:
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, "/static/js/public-form-theme.js")
            self.assertContains(response, "/static/js/public-form-motion.js")
            self.assertContains(response, "/static/css/public-form-theme.css")
            self.assertContains(response, 'role="group" aria-label="Appearance"')
            self.assertContains(response, 'data-theme-option="system"')
            self.assertContains(response, 'data-theme-option="light"')
            self.assertContains(response, 'data-theme-option="dark"')
            html = response.content.decode()
            self.assertLess(html.index("public-form-theme.js"), html.index("<style>"))

        theme_script_path = finders.find("js/public-form-theme.js")
        self.assertIsNotNone(theme_script_path)
        with open(theme_script_path, encoding="utf-8") as theme_script:
            script = theme_script.read()
        self.assertIn("diginorth-theme", script)
        self.assertIn("prefers-color-scheme: dark", script)
        self.assertIn("systemTheme.addEventListener('change'", script)
        self.assertIn("allowedPreferences.has(saved) ? saved : 'dark'", script)
        self.assertNotIn("location.reload", script)

        motion_script_path = finders.find("js/public-form-motion.js")
        self.assertIsNotNone(motion_script_path)
        with open(motion_script_path, encoding="utf-8") as motion_script:
            motion = motion_script.read()
        for state in (
            "identity.capture()", "stack.detect()", "path.define()", "network.connect()", "community.ready()",
            "builder.identify()", "team.compose()", "idea.compile()", "build.plan()", "project.submit()",
        ):
            self.assertIn(state, motion)
        self.assertIn("prefers-reduced-motion: reduce", motion)
        self.assertIn("diginorth:form-step", motion)

    def test_public_forms_render_exact_core_copy_and_home_redirect(self):
        invitation = HackathonInvitation.objects.create(
            full_name="Reference Copy Tester",
            email="reference.copy@example.com",
        )
        community = self.client.get(reverse("pages:community_register"))
        hackathon = self.client.get(
            reverse("pages:hackathon_submit_token", kwargs={"token": invitation.token})
        )

        for question in (
            "What is your full name?",
            "What name would you like community members to call you?",
            "What email address should we use to contact you?",
            "Where are you currently based?",
            "Please share your LinkedIn, GitHub, portfolio, or personal website.",
            "Which best describes you?",
            "Which area or areas of technology are you involved in?",
            "What technologies, tools, or programming languages do you currently use?",
            "How would you describe your current technical experience?",
            "How long have you been learning or working in technology?",
            "What project, product, or technical work are you currently working on?",
            "What is one project or achievement you are proud of?",
        ):
            self.assertContains(community, question)

        self.assertContains(community, "Registration Successful")
        self.assertContains(community, "Your DigiNorth Community registration has been submitted successfully.")
        self.assertContains(community, "Register for Hackathon")
        self.assertNotContains(community, "Preferred communication channel")
        self.assertContains(community, "community.submit()")
        self.assertContains(hackathon, "Registration submitted successfully")
        self.assertContains(hackathon, "We have received your details and will review your registration.")
        self.assertContains(hackathon, "You do not need to submit this form again.")
        self.assertNotContains(hackathon, "window.location.assign")

    def test_community_field_mapping_hackathon_interest_and_invalid_response(self):
        response = self.client.post(reverse("pages:community_register"), self.community_payload())
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["success"])
        registration = CommunityRegistration.objects.get(email="ada.flow@example.com")
        self.assertEqual(registration.preferred_channel, "Email")
        self.assertEqual(registration.links, "https://linkedin.example/ada, https://github.example/ada")
        self.assertEqual(registration.participant_type, "Student")
        self.assertEqual(registration.tools_languages, "Python, Django")
        self.assertEqual(registration.goals, "Build a useful product")
        self.assertEqual(registration.valuable_expectations, "Practical collaboration and trusted peers")
        self.assertEqual(registration.participation_frequency, "Twice a month")
        self.assertTrue(registration.announcement_consent)
        self.assertEqual(registration.hackathon_areas, "Software Development, Other")
        self.assertEqual(registration.hackathon_other, "Robotics")
        self.assertTrue(registration.hackathon_interest)
        invalid = self.client.post(reverse("pages:community_register"), self.community_payload(email="ada.flow@example.com"))
        self.assertEqual(invalid.status_code, 400)
        self.assertFalse(invalid.json()["success"])
        self.assertIn("email", invalid.json()["errors"])

    def test_community_non_hackathon_path_clears_conditional_fields(self):
        response = self.client.post(
            reverse("pages:community_register"),
            self.community_payload(
                email="community.only@example.com",
                hackathon_interest="No",
                hackathon_areas=["Software Development", "Other"],
                hackathon_other="Should not persist",
            ),
        )
        self.assertEqual(response.status_code, 200)
        registration = CommunityRegistration.objects.get(email="community.only@example.com")
        self.assertFalse(registration.hackathon_interest)
        self.assertEqual(registration.hackathon_areas, "")
        self.assertEqual(registration.hackathon_other, "")

    def test_hackathon_token_preservation_real_response_and_single_use(self):
        registration_response = self.client.post(reverse("pages:community_register"), self.community_payload())
        self.assertTrue(registration_response.json()["success"])
        member = CommunityRegistration.objects.get(email="ada.flow@example.com")
        staff = get_user_model().objects.create_user("inviter", password="Password123!", is_staff=True)
        self.client.force_login(staff)
        invitation_response = self.client.post(reverse("pages:dashboard_command_send_invite", kwargs={"pk": member.pk}))
        self.assertEqual(invitation_response.status_code, 302)
        invitation = HackathonInvitation.objects.get(email=member.email)
        self.client.logout()
        url = reverse("pages:hackathon_submit_token", kwargs={"token": invitation.token})
        response = self.client.post(url, self.hackathon_payload())
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertTrue(result["success"])
        submission = HackathonIdeaSubmission.objects.get()
        self.assertEqual(submission.invitation, invitation)
        self.assertEqual(result["submission_id"], submission.submission_id)
        self.assertEqual(result["status"], submission.status)
        self.assertEqual(submission.impact, "Improved farmer incomes")
        self.assertEqual(submission.additional_notes, "Accessibility needs: none")
        repeated = self.client.post(url, self.hackathon_payload())
        self.assertEqual(repeated.status_code, 409)
        self.assertFalse(repeated.json()["success"])

    def test_hackathon_rejects_missing_agreements_without_creating_submission(self):
        invitation = HackathonInvitation.objects.create(full_name="Ada Example", email="ada.flow@example.com")
        url = reverse("pages:hackathon_submit_token", kwargs={"token": invitation.token})
        response = self.client.post(url, self.hackathon_payload(agree_review="", agree_rules=""))
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()["success"])
        self.assertIn("agree_review", response.json()["errors"])
        self.assertFalse(HackathonIdeaSubmission.objects.exists())

    def test_hackathon_public_submit_route_renders_form(self):
        response = self.client.get(reverse("pages:hackathon_submit"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="hackathon-form"')
        self.assertNotContains(response, "Invitation-only access")
        self.assertNotContains(response, "Invitation Approved")

    def test_hackathon_open_registration_submission_without_token(self):
        response = self.client.post(reverse("pages:hackathon_submit"), self.hackathon_payload())
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertTrue(result["success"])
        submission = HackathonIdeaSubmission.objects.get(email="ada.flow@example.com")
        self.assertIsNone(submission.invitation)
        self.assertEqual(result["submission_id"], submission.submission_id)

    def test_standalone_hackathon_registration_persists_and_reaches_command_centre(self):
        registration_url = reverse("pages:hackathon_register")
        form_response = self.client.get(registration_url)
        self.assertEqual(form_response.status_code, 200)
        self.assertContains(form_response, 'action="/hackathon/register/"')

        response = self.client.post(registration_url, self.hackathon_payload(email="standalone@example.com"))
        submission = HackathonIdeaSubmission.objects.get(email="standalone@example.com")
        success_url = reverse(
            "pages:hackathon_registration_success",
            kwargs={"submission_id": submission.submission_id},
        )
        self.assertRedirects(response, success_url)
        success = self.client.get(success_url)
        self.assertContains(success, "Registration submitted successfully")
        self.assertContains(success, "SUBMISSION STATUS")
        self.assertContains(success, "Received")
        self.assertContains(success, "You do not need to submit this form again.")
        self.assertEqual(submission.status, "submitted")

        staff = get_user_model().objects.create_user("standalone-staff", password="Password123!", is_staff=True)
        self.client.force_login(staff)
        command_centre = self.client.get(
            reverse("pages:dashboard_command_hackathon"),
            {"q": submission.submission_id, "sub_id": submission.pk},
        )
        self.assertEqual(command_centre.status_code, 200)
        self.assertContains(command_centre, "Farm Insight")
        self.assertContains(command_centre, "standalone@example.com")

        update_status = self.client.post(
            reverse("pages:dashboard_command_update_submission_status", kwargs={"pk": submission.pk}),
            {"status": "under_review", "assigned_judge": "", "admin_notes": ""},
        )
        self.assertEqual(update_status.status_code, 302)
        submission.refresh_from_db()
        self.assertEqual(submission.status, "under_review")

        form_source = form_response.content.decode()
        self.assertIn("sessionStorage", form_source)
        self.assertIn("showSuccessState({ persist: true, scroll: true })", form_source)
        self.assertNotIn("window.location.assign(payload.success_url)", form_source)

    def test_standalone_hackathon_registration_validation_stays_in_existing_form(self):
        response = self.client.post(
            reverse("pages:hackathon_register"),
            self.hackathon_payload(email="invalid@example.com", agree_rules=""),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()["success"])
        self.assertIn("agree_rules", response.json()["errors"])
        self.assertFalse(HackathonIdeaSubmission.objects.filter(email="invalid@example.com").exists())

    def test_hackathon_team_submission_preserves_team_fields(self):
        invitation = HackathonInvitation.objects.create(full_name="Team Lead", email="team.lead@example.com")
        url = reverse("pages:hackathon_submit_token", kwargs={"token": invitation.token})
        response = self.client.post(
            url,
            self.hackathon_payload(
                full_name="Team Lead",
                email="team.lead@example.com",
                submission_type="Team",
                team_name="Northern Builders",
                team_members="Amina — amina@example.com\nBello — bello@example.com",
            ),
        )
        self.assertEqual(response.status_code, 200)
        submission = HackathonIdeaSubmission.objects.get(invitation=invitation)
        self.assertEqual(submission.submission_type, "Team")
        self.assertEqual(submission.team_name, "Northern Builders")
        self.assertIn("Amina", submission.team_members)

    def test_hackathon_team_submission_structured_inputs(self):
        invitation = HackathonInvitation.objects.create(full_name="Lead Developer", email="team_struct@example.com")
        url = reverse("pages:hackathon_submit_token", kwargs={"token": invitation.token})
        payload = self.hackathon_payload(
            full_name="Lead Developer",
            email="team_struct@example.com",
            submission_type="Team",
            team_name="CyberTech",
        )
        payload.pop("team_members", None)
        payload["team_member_name"] = ["Member One", "Member Two"]
        payload["team_member_contact"] = ["08011112222", "member2@example.com"]
        response = self.client.post(url, payload)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["success"])
        submission = HackathonIdeaSubmission.objects.get(invitation=invitation)
        self.assertIn("Member One — 08011112222", submission.team_members)
        self.assertIn("Member Two — member2@example.com", submission.team_members)

    def test_hackathon_team_submission_backend_max_five_members_limit(self):
        invitation = HackathonInvitation.objects.create(full_name="Lead Six", email="team_limit@example.com")
        url = reverse("pages:hackathon_submit_token", kwargs={"token": invitation.token})
        payload = self.hackathon_payload(
            full_name="Lead Six",
            email="team_limit@example.com",
            submission_type="Team",
            team_name="OverLimit Team",
        )
        payload.pop("team_members", None)
        payload["team_member_name"] = [f"Member {i}" for i in range(1, 7)]
        payload["team_member_contact"] = [f"contact{i}@example.com" for i in range(1, 7)]
        response = self.client.post(url, payload)
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()["success"])
        self.assertIn("team_members", response.json()["errors"])
        self.assertFalse(HackathonIdeaSubmission.objects.filter(invitation=invitation).exists())

    def test_hackathon_team_submission_missing_member_details_validation(self):
        invitation = HackathonInvitation.objects.create(full_name="Lead Incomplete", email="team_missing@example.com")
        url = reverse("pages:hackathon_submit_token", kwargs={"token": invitation.token})
        payload = self.hackathon_payload(
            full_name="Lead Incomplete",
            email="team_missing@example.com",
            submission_type="Team",
            team_name="Incomplete Team",
        )
        payload.pop("team_members", None)
        payload["team_member_name"] = ["Incomplete Member"]
        payload["team_member_contact"] = [""]
        response = self.client.post(url, payload)
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()["success"])
        self.assertIn("team_members", response.json()["errors"])
        self.assertFalse(HackathonIdeaSubmission.objects.filter(invitation=invitation).exists())

    def test_hackathon_dashboard_renders_with_filters_and_selection(self):
        staff = get_user_model().objects.create_user("flowstaff", password="Password123!", is_staff=True)
        submission = HackathonIdeaSubmission.objects.create(**{key: value for key, value in self.hackathon_payload().items() if key not in {"roles", "top_tasks", "supporting_materials_types", "agree_review", "agree_rules"}}, roles="Frontend developer", top_tasks="Research", supporting_materials_types="None", agree_review=True, agree_rules=True)
        self.client.force_login(staff)
        response = self.client.get(reverse("pages:dashboard_command_hackathon"), {"q": "Farm", "sub_id": submission.pk})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Farm Insight")


class EmailSystemTests(TestCase):
    def setUp(self):
        self.staff = get_user_model().objects.create_user("mailer", password="Password123!", is_staff=True)
        self.allowed = CommunityRegistration.objects.create(full_name="Allowed", email="allowed@example.com", announcement_consent=True, hackathon_interest=True, rules_agreement=True)
        CommunityRegistration.objects.create(full_name="Opted out", email="out@example.com", announcement_consent=False, rules_agreement=True)

    def test_segments_consent_suppression_campaign_and_console_queue(self):
        self.assertEqual([r.email for r in EmailService.recipients_for("community_announcements")], ["allowed@example.com"])
        EmailSuppression.objects.create(email="allowed@example.com", reason="bounced")
        self.assertEqual(EmailService.recipients_for("hackathon_interested"), [])
        EmailSuppression.objects.all().delete()
        recipients = EmailService.recipients_for("hackathon_interested")
        campaign = EmailService.create_campaign(creator=self.staff, title="Reminder", subject="Hello {{ full_name }}", body_html="Hi {{ full_name }}", body_text="Hi", audience_type="hackathon_interested", recipients=recipients, recipient_limit=1)
        self.assertEqual(campaign.recipients.count(), 1)
        self.assertRaises(ValueError, EmailService.create_campaign, creator=self.staff, title="Bad", subject="x", body_html="x", body_text="x", audience_type="hackathon_interested", recipients=recipients, recipient_limit=2)
        self.assertEqual(EmailService.process_queue(), 1)
        self.assertEqual(campaign.recipients.get().status, "sent")

    def test_transactional_idempotency_and_community_confirmation(self):
        message, created = EmailService.queue_transactional(message_type="test", recipient_email="person@example.com", recipient_name="Person", subject="Subject", html="Hi", text="Hi", source_type="test", source_object_id=1, idempotency_key="test/1")
        _, duplicate = EmailService.queue_transactional(message_type="test", recipient_email="person@example.com", recipient_name="Person", subject="Subject", html="Hi", text="Hi", source_type="test", source_object_id=1, idempotency_key="test/1")
        self.assertTrue(created); self.assertFalse(duplicate)
        self.assertEqual(EmailService.process_queue(), 1)
        self.assertEqual(message.__class__.objects.get(pk=message.pk).status, "sent")

    def test_queue_claim_does_not_send_sending_or_terminal_messages_twice(self):
        queued, _ = EmailService.queue_transactional(message_type="queue", recipient_email="queued@example.com", recipient_name="", subject="x", html="x", text="x", source_type="", source_object_id=1, idempotency_key="queue/1")
        sending, _ = EmailService.queue_transactional(message_type="sending", recipient_email="sending@example.com", recipient_name="", subject="x", html="x", text="x", source_type="", source_object_id=2, idempotency_key="queue/2")
        sending.status = "sending"; sending.save(update_fields=["status"])
        self.assertEqual(EmailService.process_queue(limit=10), 1)
        queued.refresh_from_db(); sending.refresh_from_db()
        self.assertEqual(queued.status, "sent")
        self.assertEqual(sending.status, "sending")
        self.assertEqual(EmailService.process_queue(limit=10), 0)

    def _webhook_headers(self, body, event_id="evt-1"):
        secret = b"test-signing-secret"
        encoded = "whsec_" + base64.b64encode(secret).decode()
        timestamp = "1700000000"
        signature = base64.b64encode(hmac.new(secret, f"{event_id}.{timestamp}.".encode() + body, hashlib.sha256).digest()).decode()
        return encoded, {"HTTP_SVIX_ID": event_id, "HTTP_SVIX_TIMESTAMP": timestamp, "HTTP_SVIX_SIGNATURE": f"v1,{signature}"}

    def test_resend_webhook_signature_events_and_deduplication(self):
        message, _ = EmailService.queue_transactional(message_type="webhook", recipient_email="webhook@example.com", recipient_name="", subject="x", html="x", text="x", source_type="", source_object_id=1, idempotency_key="webhook/1")
        message.provider_message_id = "provider-1"; message.status = "sent"; message.save()
        url = reverse("pages:resend_webhook")
        self.assertEqual(self.client.post(url, b"{}", content_type="application/json").status_code, 400)
        self.assertEqual(self.client.post(url, b"{}", content_type="application/json", HTTP_SVIX_ID="bad", HTTP_SVIX_TIMESTAMP="1", HTTP_SVIX_SIGNATURE="v1,bad").status_code, 400)
        payload = json.dumps({"type": "email.delivered", "data": {"email_id": "provider-1", "to": ["webhook@example.com"]}}).encode()
        secret, headers = self._webhook_headers(payload, "evt-delivered")
        with override_settings(RESEND_WEBHOOK_SECRET=secret):
            response = self.client.post(url, payload, content_type="application/json", **headers)
            self.assertEqual(response.status_code, 200)
            response = self.client.post(url, payload, content_type="application/json", **headers)
            self.assertEqual(response.status_code, 200)
        message.refresh_from_db(); self.assertEqual(message.status, "delivered")
        self.assertEqual(EmailEvent.objects.filter(provider_event_id="evt-delivered").count(), 1)

    def test_resend_webhook_bounce_and_complaint_suppress(self):
        url = reverse("pages:resend_webhook")
        message, _ = EmailService.queue_transactional(message_type="webhook", recipient_email="bad@example.com", recipient_name="", subject="x", html="x", text="x", source_type="", source_object_id=1, idempotency_key="webhook/2")
        message.provider_message_id = "provider-2"; message.save()
        for event_type, event_id in (("email.bounced", "evt-bounce"), ("email.complained", "evt-complaint")):
            payload = json.dumps({"type": event_type, "data": {"email_id": "provider-2", "to": ["bad@example.com"]}}).encode()
            secret, headers = self._webhook_headers(payload, event_id)
            with override_settings(RESEND_WEBHOOK_SECRET=secret):
                self.assertEqual(self.client.post(url, payload, content_type="application/json", **headers).status_code, 200)
        self.assertTrue(EmailSuppression.objects.filter(email="bad@example.com").exists())

    def test_campaign_quantity_boundaries_and_preview_consistency(self):
        CommunityRegistration.objects.create(full_name="Second", email="second@example.com", announcement_consent=True, rules_agreement=True)
        recipients = EmailService.recipients_for("community_announcements")
        self.assertEqual(len(recipients), 2)
        campaign = EmailService.create_campaign(creator=self.staff, title="Exact", subject="x", body_html="x", body_text="x", audience_type="community_announcements", recipients=recipients, recipient_limit=2)
        self.assertEqual(list(campaign.recipients.values_list("recipient_email", flat=True)), [r.email for r in recipients])
        for invalid in (0, -1, 3):
            with self.assertRaises(ValueError):
                EmailService.create_campaign(creator=self.staff, title=str(invalid), subject="x", body_html="x", body_text="x", audience_type="community_announcements", recipients=recipients, recipient_limit=invalid)

    def test_preview_and_search_permissions_and_selected_id_safety(self):
        preview = reverse("pages:dashboard_email_recipient_preview")
        search = reverse("pages:dashboard_email_recipient_search")
        self.assertEqual(self.client.post(preview, {}).status_code, 302)
        self.client.force_login(self.staff)
        self.assertEqual(self.client.post(preview, {}).status_code, 403)
        self.assertEqual(self.client.get(search, {"q": "Al"}).status_code, 403)
        self.staff.user_permissions.add(Permission.objects.get(codename="send_email_campaign"))
        response = self.client.post(preview, {"recipient_mode": "selected", "source": "community", "selected_ids": [self.allowed.pk, "999999"], "recipient_limit": "1"})
        self.assertEqual(response.status_code, 200); self.assertEqual(response.json()["recipients"][0]["email"], "allowed@example.com")
        self.assertEqual(self.client.get(search, {"q": "Al"}).status_code, 200)

    def test_campaign_permissions_retry_and_test_email_isolation(self):
        url = reverse("pages:dashboard_command_communication")
        self.client.force_login(self.staff)
        payload = {"title": "Campaign", "subject": "Subject", "message": "Body", "recipient_mode": "audience", "audience": "community_announcements"}
        self.assertEqual(self.client.post(url, payload).status_code, 403)
        self.staff.user_permissions.add(Permission.objects.get(codename="send_email_campaign"))
        self.assertEqual(self.client.post(url, payload).status_code, 302)
        campaign = EmailCampaign.objects.get(title="Campaign")
        recipient = campaign.recipients.get(); recipient.status="failed"; recipient.save()
        self.assertEqual(self.client.post(reverse("pages:dashboard_campaign_retry", args=[campaign.pk])).status_code, 403)
        before = EmailCampaignRecipient.objects.count()
        self.client.post(url, {"title":"Test", "subject":"Test", "message":"Body", "action":"test", "test_email":"test@example.com"})
        self.assertEqual(EmailCampaignRecipient.objects.count(), before)

    def test_webhook_sent_failed_malformed_and_unknown_message_are_safe(self):
        url = reverse("pages:resend_webhook")
        message, _ = EmailService.queue_transactional(message_type="hook", recipient_email="hook@example.com", recipient_name="", subject="x", html="x", text="x", source_type="", source_object_id=9, idempotency_key="hook/9")
        message.provider_message_id="known"; message.save()
        for kind, event_id, expected in (("email.sent", "evt-sent", "sent"), ("email.failed", "evt-failed", "failed")):
            body=json.dumps({"type":kind,"data":{"email_id":"known","to":["hook@example.com"]}}).encode(); secret,headers=self._webhook_headers(body,event_id)
            with override_settings(RESEND_WEBHOOK_SECRET=secret): self.assertEqual(self.client.post(url,body,content_type="application/json",**headers).status_code,200)
            message.refresh_from_db(); self.assertEqual(message.status,expected)
        bad=b"{"; secret,headers=self._webhook_headers(bad,"evt-json")
        with override_settings(RESEND_WEBHOOK_SECRET=secret): self.assertEqual(self.client.post(url,bad,content_type="application/json",**headers).status_code,400)
        body=json.dumps({"type":"email.delivered","data":{"email_id":"unknown","to":["x@example.com"]}}).encode(); secret,headers=self._webhook_headers(body,"evt-unknown")
        with override_settings(RESEND_WEBHOOK_SECRET=secret): self.client.post(url,body,content_type="application/json",**headers)
        message.refresh_from_db(); self.assertEqual(message.provider_message_id,"known")


class ApiEndpointTests(TestCase):
    def test_api_community_register(self):
        url = reverse("pages:api_community_register")
        payload = {
            "fullName": "API User",
            "email": "apiuser@example.com",
            "phone": "+2348000000000",
            "state": "Kano",
            "techSkill": "Python",
            "isNewToTech": "no",
            "motivation": "Learning Django REST"
        }
        res = self.client.post(url, json.dumps(payload), content_type="application/json")
        if res.status_code != 201:
            print("COMMUNITY ERRORS:", res.json())
        self.assertEqual(res.status_code, 201)
        data = res.json()
        self.assertTrue(data["success"])
        self.assertIn("DN-COMM-", data["member_id"])

        member = CommunityRegistration.objects.get(email="apiuser@example.com")
        self.assertEqual(member.full_name, "API User")
        self.assertEqual(member.location, "Kano")

    def test_api_hackathon_submit(self):
        url = reverse("pages:api_hackathon_submit")
        payload = {
            "fullName": "Hack Builder",
            "email": "builder@example.com",
            "phone": "+2348000000001",
            "type": "team",
            "teamName": "North Coders",
            "ideaTitle": "AgriAI",
            "category": "Artificial Intelligence",
            "oneSentenceDescription": "AI for agriculture",
            "problemSolved": "Low crop yield",
            "proposedSolution": "AI smart sensor"
        }
        res = self.client.post(url, json.dumps(payload), content_type="application/json")
        if res.status_code != 201:
            print("HACKATHON ERRORS:", res.json())
        self.assertEqual(res.status_code, 201)
        data = res.json()
        self.assertTrue(data["success"])
        self.assertIn("submission_id", data)

        sub = HackathonIdeaSubmission.objects.get(email="builder@example.com")
        self.assertEqual(sub.idea_title, "AgriAI")
        self.assertEqual(sub.team_name, "North Coders")
