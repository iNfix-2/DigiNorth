"""The community: the feed, replies and cheers, moderation, pictures, project updates, the member directory,
weekly challenges with points, streaks and badges, the home-page panel and the emails about it."""
from datetime import datetime, time, timedelta
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from config.accounts.member_links import member_destination
from config.accounts.models import Role, Scope
from config.engage import jobs
from config.engage import points as P
from config.engage.community import announce, announce_due
from config.engage.emails import member_email, waiting_for
from config.engage.models import Challenge, Cheer, Comment, DirectoryChoice, Email, Opening, Post, Switch, Unsubscribe
from config.operations import models as m, policies as p
from config.operations.views import notice_queryset
from config.people.models import AuditEvent, Capability, Profile, WorkspaceGrant
from config.test_people import workspace


def picture(kind="PNG", size=(2400, 1200)):
    data = BytesIO()
    Image.new("RGB", size, (20, 90, 200)).save(data, format=kind)
    return SimpleUploadedFile("photo." + kind.lower(), data.getvalue(), content_type="image/" + kind.lower())


def running(title="Introduce yourself", days=6, points=10, by=None):
    now = timezone.now()
    return Challenge.objects.create(title=title, brief="Say hello and what you want to build.", starts=now - timedelta(hours=1),
                                    ends=now + timedelta(days=days), points=points, created_by=by)


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"], PUBLIC_BASE_URL="https://diginorth.test")
class CommunityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.member = workspace("ada", Role.MEMBER, Scope.ECOSYSTEM)
        cls.other = workspace("bala", Role.MEMBER, Scope.ECOSYSTEM)
        cls.third = workspace("chidi", Role.MEMBER, Scope.ECOSYSTEM)
        cls.manager = workspace("dayo", Role.MANAGEMENT, Scope.ECOSYSTEM)
        for capability in set(Capability.values) | set(p.GRANTS.values()):
            WorkspaceGrant.objects.get_or_create(workspace=cls.manager, capability=capability)
        Profile.objects.update_or_create(identity=cls.member.identity, defaults={
            "institution": "AFIT", "skills": "Python, design", "interests": "drones", "phone": "08000000001",
            "location": "Kaduna", "biography": "A private biography"})
        cls.stage = m.ProjectStage.objects.create(scope=Scope.ECOSYSTEM, name="Prototype", position=100)
        cls.project = m.Project.objects.create(title="SmartAttend", objectives="Attendance by phone.", stage=cls.stage,
                                               lead=cls.other, created_by=cls.manager, scope=Scope.ECOSYSTEM)
        Opening.objects.create(project=cls.project, opened_by=cls.manager)

    def use(self, who):
        self.client.force_login(who.identity.user)

    def post(self, who, body="Hello everyone", **extra):
        self.use(who)
        return self.client.post(reverse("community-feed"), {"body": body, "kind": extra.pop("kind", "update"), **extra})

    # ---- The feed ----------------------------------------------------------------------------------------------------

    def test_members_post_reply_and_cheer_and_the_author_is_told(self):
        response = self.post(self.member, "I'm learning Python. Who else is?", kind="question")
        item = Post.objects.get()
        self.assertRedirects(response, reverse("community-feed") + f"#post-{item.pk}", fetch_redirect_response=False)
        self.assertEqual((item.author, item.kind), (self.member, "question"))
        self.use(self.other)
        page = self.client.get(reverse("community-feed"))
        self.assertContains(page, "I&#x27;m learning Python")
        self.assertContains(page, "Ada Fixture")
        self.client.post(reverse("community-act"), {"op": "comment", "post": item.pk, "body": "Me too! Let's pair."})
        self.client.post(reverse("community-act"), {"op": "cheer", "post": item.pk})
        self.assertEqual(Comment.objects.get().author, self.other)
        self.assertTrue(Cheer.objects.filter(post=item, member=self.other).exists())
        # Cheering twice takes the cheer back, and cheering again never tells the author twice.
        self.client.post(reverse("community-act"), {"op": "cheer", "post": item.pk})
        self.client.post(reverse("community-act"), {"op": "cheer", "post": item.pk})
        notices = m.Notice.objects.filter(workspace=self.member, kind="community")
        self.assertEqual(sorted(n.title for n in notices), ["Bala Fixture cheered your post", "Bala Fixture replied to your post"])
        # The notices show in the bell and in Notifications, and open the post.
        self.assertEqual(notice_queryset(self.member).filter(kind="community").count(), 2)
        self.assertEqual(len([n for n in p.visible_notices(self.member) if n.kind == "community"]), 2)
        self.use(self.member)
        reply = notices.get(title__contains="replied")
        self.assertRedirects(self.client.post(reverse("operations:notice", args=[reply.pk])), reverse("community-post", args=[item.pk]),
                             fetch_redirect_response=False)
        reply.refresh_from_db()
        self.assertIsNotNone(reply.read)
        # A third person replying tells both the author and the earlier replier.
        self.use(self.third)
        self.client.post(reverse("community-act"), {"op": "comment", "post": item.pk, "body": "Count me in."})
        self.assertTrue(m.Notice.objects.filter(workspace=self.other, title="Chidi Fixture replied to a post you replied to").exists())

    def test_only_the_author_deletes_and_only_management_pins_and_hides(self):
        self.post(self.member, "Buy cheap followers here")
        item = Post.objects.get()
        self.use(self.other)
        for op in ("delete", "pin", "hide"):
            self.assertEqual(self.client.post(reverse("community-act"), {"op": op, "post": item.pk}).status_code, 403)
        self.use(self.manager)
        self.client.post(reverse("community-act"), {"op": "hide", "post": item.pk})
        item.refresh_from_db()
        self.assertIsNotNone(item.hidden)
        self.assertTrue(AuditEvent.objects.filter(action="community-post-hide", target=item.pk).exists())
        self.assertEqual(self.client.get(reverse("community-post", args=[item.pk])).status_code, 200)
        self.use(self.other)
        self.assertEqual(self.client.get(reverse("community-post", args=[item.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("community-feed")), "cheap followers")
        # The author can still delete their own post.
        self.use(self.member)
        self.client.post(reverse("community-act"), {"op": "delete", "post": item.pk})
        self.assertFalse(Post.objects.exists())

    def test_pictures_are_made_smaller_and_saved_as_jpeg_and_other_files_are_refused(self):
        self.post(self.member, "Our first prototype", kind="showcase", image=picture())
        item = Post.objects.get()
        saved = Image.open(BytesIO(bytes(item.image)))
        self.assertEqual((saved.format, max(saved.size)), ("JPEG", 1600))
        self.use(self.other)
        shown = self.client.get(reverse("community-post-image", args=[item.pk]))
        self.assertEqual((shown.status_code, shown["Content-Type"], shown["X-Content-Type-Options"]), (200, "image/jpeg", "nosniff"))
        self.post(self.member, "Not a picture", image=SimpleUploadedFile("x.png", b"<script>alert(1)</script>", content_type="image/png"))
        self.assertEqual(Post.objects.count(), 1)

    def test_links_must_be_web_addresses_and_text_is_never_run_as_html(self):
        self.post(self.member, "<script>alert('x')</script> see https://example.org", link="javascript:alert(1)")
        self.assertFalse(Post.objects.exists())
        self.post(self.member, "<script>alert('x')</script> see https://example.org", link="https://github.com/diginorth")
        page = self.client.get(reverse("community-feed"))
        self.assertNotContains(page, "<script>alert")
        self.assertContains(page, 'href="https://example.org"')
        self.assertContains(page, 'href="https://github.com/diginorth"')

    def test_project_updates_come_only_from_the_team_and_show_on_projects_to_join(self):
        self.post(self.member, "We finished the login page", project=self.project.pk)
        self.assertFalse(Post.objects.exists())
        self.post(self.other, "We finished the login page", project=self.project.pk)
        update = Post.objects.get()
        self.assertEqual((update.kind, update.project), ("project", self.project))
        # The lead says which roles the team needs and a first task, and members see them with the latest update.
        self.client.post(reverse("open-projects"), {"op": "edit", "project": self.project.pk, "looking_for": "Two builders",
                                                    "roles": "- Front-end developer\nTester\n\n", "first_task": "Test sign-up on your phone."})
        opening = Opening.objects.get(project=self.project)
        self.assertEqual((opening.roles, opening.first_task, opening.closed), ("Front-end developer\nTester", "Test sign-up on your phone.", None))
        self.use(self.member)
        page = self.client.get(reverse("open-projects"))
        for words in ("Front-end developer", "Tester"):
            self.assertContains(page, words)
        # The member design puts the first task and the latest update on the project's own page.
        detail = self.client.get(reverse("project-page", args=[self.project.pk]))
        for words in ("Test sign-up on your phone.", "We finished the login page"):
            self.assertContains(detail, words)
        # Someone who doesn't lead the project can't change what it needs.
        self.assertEqual(self.client.post(reverse("open-projects"), {"op": "edit", "project": self.project.pk, "roles": "x"}).status_code, 404)

    # ---- The member directory ------------------------------------------------------------------------------------------

    def test_the_directory_shows_skills_but_never_contact_details_and_people_can_leave_it(self):
        self.use(self.other)
        page = self.client.get(reverse("members"))
        for words in ("Ada Fixture", "AFIT", "Python", "design", "Chidi Fixture"):
            self.assertContains(page, words)
        card = self.client.get(reverse("member-card", args=[self.member.pk]))
        self.assertContains(card, "drones")
        for private in ("ada@example.test", "08000000001", "Kaduna", "A private biography"):
            self.assertNotContains(page, private)
            self.assertNotContains(card, private)
        found = self.client.get(reverse("members"), {"q": "python"})
        self.assertContains(found, "Ada Fixture")
        self.assertNotContains(found, "Chidi Fixture")
        # Ada leaves: others no longer see her card or a link to it.
        self.use(self.member)
        self.client.post(reverse("members"), {"op": "hide"})
        self.assertTrue(DirectoryChoice.objects.get(workspace=self.member).hidden)
        self.assertContains(self.client.get(reverse("members")), "Show me in People")
        self.use(self.other)
        self.assertNotContains(self.client.get(reverse("members")), "Ada Fixture")
        self.assertEqual(self.client.get(reverse("member-card", args=[self.member.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("member-photo", args=[self.member.pk])).status_code, 404)

    # ---- Weekly challenges ---------------------------------------------------------------------------------------------

    def test_management_sets_a_challenge_everyone_is_told_once_and_each_member_enters_once(self):
        from config.behaviour.features import set_feature
        set_feature("challenge_start", False)   # the bell notice for everyone; test_plan covers the switch on
        self.use(self.member)
        self.assertEqual(self.client.get(reverse("challenge-new")).status_code, 403)
        self.use(self.manager)
        today = timezone.localdate()
        response = self.client.post(reverse("challenge-new"), {"title": "Introduce yourself", "brief": "Say hello.", "points": 10,
                                                               "start_day": today.isoformat(), "end_day": (today + timedelta(days=5)).isoformat()})
        item = Challenge.objects.get()
        self.assertRedirects(response, reverse("challenge", args=[item.pk]), fetch_redirect_response=False)
        self.assertIsNotNone(item.announced)
        told = m.Notice.objects.filter(event_key=f"community:challenge:{item.pk}")
        self.assertEqual(set(told.values_list("workspace", flat=True)), {self.member.pk, self.other.pk, self.third.pk, self.manager.pk})
        self.assertEqual(announce(item) + announce_due(), 0)
        self.use(self.member)
        self.client.post(reverse("challenge", args=[item.pk]), {"body": "Hi, I'm Ada and I want to build a drone."})
        self.client.post(reverse("challenge", args=[item.pk]), {"body": "A second entry"})
        entry = Post.objects.get()
        self.assertEqual((entry.kind, entry.challenge), ("entry", item))
        self.assertEqual(P.standing(self.member)["month"], 10)
        self.assertIn("Challenge taker", [name for name, *_ in P.badges(self.member)])
        self.assertEqual(P.leaderboard(self.member)[0]["workspace"], self.member)
        self.assertContains(self.client.get(reverse("challenges")), "You&#x27;re in")

    def test_a_challenge_that_has_not_started_is_hidden_from_members_and_announced_on_its_day(self):
        from config.behaviour.features import set_feature
        set_feature("challenge_start", False)   # the bell notice for everyone; test_plan covers the switch on
        now = timezone.now()
        item = Challenge.objects.create(title="Pick a project", brief="Ask to join one.", starts=now + timedelta(days=3),
                                        ends=now + timedelta(days=9), created_by=self.manager)
        self.use(self.member)
        self.assertEqual(self.client.get(reverse("challenge", args=[item.pk])).status_code, 404)
        self.assertEqual(announce_due(now), 0)
        self.assertEqual(announce_due(now + timedelta(days=3, minutes=1)), 1)
        self.assertEqual(announce_due(now + timedelta(days=3, minutes=11)), 0)
        self.assertEqual(m.Notice.objects.filter(event_key=f"community:challenge:{item.pk}").count(), 4)

    def test_points_have_weekly_caps_and_streaks_count_weeks_in_a_row(self):
        now = timezone.now()
        for count in range(5):
            Post.objects.create(author=self.member, body=f"Post {count}: what I learnt this week")
        Post.objects.create(author=self.member, body="ok")  # near-empty posts earn nothing
        self.assertEqual(P.scores([self.member.pk])[self.member.pk], P.POST * P.POST_CAP)
        self.assertEqual(P.streak(self.member.pk), 1)
        for weeks in (1, 2):
            older = Post.objects.create(author=self.member, body="Earlier: what I tried that week")
            Post.objects.filter(pk=older.pk).update(created=now - timedelta(weeks=weeks))
        self.assertEqual(P.streak(self.member.pk), 3)
        self.assertIn("On a roll", [name for name, *_ in P.badges(self.member)])

    # ---- Home page, emails and links ------------------------------------------------------------------------------------

    def test_the_home_page_shows_this_week_and_the_challenge(self):
        item = running(by=self.manager)
        self.post(self.other, "Hello from Bala")
        self.use(self.member)
        page = self.client.get(reverse("dashboard"))
        # Home's activity list carries the running challenge and new posts (approved member design, screens 01-02).
        self.assertContains(page, "posted a weekly challenge")
        self.assertContains(page, item.title)
        self.assertContains(page, 'href="' + reverse("challenge", args=[item.pk]) + '"')
        self.assertContains(page, "Hello from Bala")
        self.assertContains(page, 'href="' + reverse("community-feed") + '"')

    def test_the_weekly_email_brings_the_challenge_replies_and_new_posts(self):
        item = running(by=self.manager)
        self.post(self.member, "My first post")
        mine = Post.objects.get()
        Comment.objects.create(post=mine, author=self.other, body="Welcome, Ada!")
        Post.objects.create(author=self.third, body="Anyone doing the drone project?")
        found = waiting_for(self.member, timezone.now() - timedelta(days=7))
        self.assertEqual((found["challenge"], found["feed_count"], len(found["answers"])), (item, 1, 1))
        subject, html, text = member_email(self.member, "weekly", 1, since=timezone.now() - timedelta(days=7))
        self.assertIn("1 reply to you", subject)
        self.assertIn("a new challenge", subject)
        for words in ("Replies to you", "Welcome, Ada!", item.title, "On the community feed", "Anyone doing the drone project?"):
            self.assertIn(words, html)
        # After taking part, the challenge is no longer in the email.
        Post.objects.create(author=self.member, body="Entry", kind="entry", challenge=item)
        self.assertIsNone(waiting_for(self.member, timezone.now() - timedelta(days=7))["challenge"])

    def test_reply_emails_go_once_a_day_only_when_on_and_never_after_stopping(self):
        self.post(self.member, "My first post")
        mine = Post.objects.get()
        midday = timezone.make_aware(datetime.combine(timezone.localdate(), time(13)))
        Post.objects.filter(pk=mine.pk).update(created=midday - timedelta(hours=4))
        reply = Comment.objects.create(post=mine, author=self.other, body="Nice one")
        Comment.objects.filter(pk=reply.pk).update(created=midday - timedelta(hours=1))
        # Ada last signed in before the reply came, so she hasn't seen it. (Times are fixed, so the test passes at any hour.)
        type(self.member.identity.user).objects.filter(pk=self.member.identity.user_id).update(last_login=midday - timedelta(hours=3))
        jobs.tick(write=lambda *_: None, now=midday)
        self.assertFalse(Email.objects.filter(kind="replies").exists())
        Switch.objects.create(key="replies", on=True)
        self.assertEqual(jobs.replies(midday, force=True), 1)
        self.assertEqual(jobs.replies(midday, force=True), 0)
        email = Email.objects.get(kind="replies")
        self.assertEqual((email.workspace, email.subject), (self.member, "Bala Fixture replied to you on DigiNorth"))
        self.assertIn("Nice one", email.html)
        self.assertIn("Stop emails about replies", email.html)
        Email.objects.all().delete()
        Unsubscribe.objects.create(workspace=self.member, kind="replies")
        self.assertEqual(jobs.replies(midday, force=True), 0)

    def test_email_links_can_open_the_community_pages_after_sign_in(self):
        self.post(self.member, "Hello")
        item = Post.objects.get()
        challenge = running(by=self.manager)
        for path in (reverse("community-feed"), reverse("community-post", args=[item.pk]), reverse("members"),
                     reverse("member-card", args=[self.member.pk]), reverse("challenges"), reverse("challenge", args=[challenge.pk])):
            self.assertEqual(member_destination(path), path)

    def test_people_signed_out_are_sent_to_sign_in(self):
        self.client.logout()
        for name in ("community-feed", "members", "challenges"):
            response = self.client.get(reverse(name))
            self.assertEqual(response.status_code, 302)
            self.assertIn("login", response["Location"])
