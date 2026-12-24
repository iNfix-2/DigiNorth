"""What's new: the activity emails up to three times a day, today's launch email, browser alerts and the page popup."""
from datetime import timedelta

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from config.accounts.models import Role, Scope
from config.engage import jobs, news
from config.engage.models import Email, Post, Switch, Visit
from config.guide.models import GuideProgress
from config.operations import models as m
from config.operations.models import OutreachOptOut
from config.people.models import ApplicantIntake, RegistrationApproval
from config.test_people import workspace


def lagos(day_offset, hour, minute=5):
    """A moment at this Lagos hour, day_offset days from today."""
    local = timezone.localtime(timezone.now()) + timedelta(days=day_offset)
    return local.replace(hour=hour, minute=minute, second=0, microsecond=0)


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"], PUBLIC_BASE_URL="https://diginorth.test")
class NewsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.member = workspace("ada", Role.MEMBER, Scope.ECOSYSTEM)
        cls.other = workspace("bala", Role.MEMBER, Scope.ECOSYSTEM)
        cls.manager = workspace("dayo", Role.MANAGEMENT, Scope.ECOSYSTEM)

    def use(self, who):
        self.client.force_login(who.identity.user)

    def news(self, who):
        return Email.objects.filter(kind=Email.Kind.NEWS, workspace__identity=who.identity)

    def test_slots_are_morning_afternoon_and_evening_and_never_at_night(self):
        self.assertIsNone(news.slot_for(lagos(1, 7)))
        self.assertEqual([news.slot_for(lagos(1, h)) for h in (8, 12, 13, 17, 18, 20)], [0, 0, 1, 1, 2, 2])
        self.assertIsNone(news.slot_for(lagos(1, 21)))

    def test_a_post_reaches_everyone_else_once_and_never_its_author(self):
        Post.objects.create(author=self.other, body="We just finished the SmartAttend login screen!", kind="showcase")
        self.assertEqual(news.activity(lagos(1, 8)), 2)
        email = self.news(self.member).get()
        self.assertIn("Bala Fixture posted on DigiNorth", email.subject)
        self.assertIn("SmartAttend login screen", email.html)
        self.assertIn("/go/", email.html)
        self.assertIn("Stop these activity emails", email.html)
        self.assertFalse(self.news(self.other).exists())
        # Nothing new since: the afternoon writes nothing, and running the same slot again writes nothing.
        self.assertEqual(news.activity(lagos(1, 8, 40)), 0)
        self.assertEqual(news.activity(lagos(1, 13)), 0)

    def test_members_who_have_not_finished_getting_started_see_their_next_step_first(self):
        Post.objects.create(author=self.other, body="Who wants to pair on the AFIT Nest screen?", kind="question")
        news.activity(lagos(1, 8))
        email = self.news(self.member).get()
        self.assertIn("Your next step", email.html)
        self.assertIn("Complete your profile", email.html)
        self.assertLess(email.html.index("Your next step"), email.html.index("AFIT Nest screen"))
        self.assertIn("YOUR NEXT STEP", email.text)
        # Managers have no member checklist, and the step alone never makes an email.
        self.assertIsNone(news.next_step(self.manager))
        self.assertEqual(news.activity(lagos(1, 13)), 0)

    def test_at_most_three_a_day_and_never_two_within_three_hours(self):
        for hour in (8, 13, 18):
            Post.objects.create(author=self.other, body=f"Update at {hour}", kind="update")
            Post.objects.filter(body=f"Update at {hour}").update(created=lagos(1, hour, 0))
            news.activity(lagos(1, hour))
        self.assertEqual(self.news(self.member).count(), 3)
        Post.objects.create(author=self.other, body="One more", kind="update")
        Post.objects.filter(body="One more").update(created=lagos(1, 19, 0))
        self.assertEqual(news.activity(lagos(1, 20)), 0)
        # Gap: a slot less than three hours after the last email waits.
        self.news(self.member).delete()
        Email.objects.create(kind=Email.Kind.NEWS, key="news:manual", address="ada@example.test", workspace=self.member,
                             subject="x", html="x", text="x")
        Email.objects.filter(key="news:manual").update(created=lagos(2, 12, 0))
        Post.objects.create(author=self.other, body="Late morning", kind="update")
        Post.objects.filter(body="Late morning").update(created=lagos(2, 12, 30))
        news.activity(lagos(2, 13))
        self.assertFalse(self.news(self.member).exclude(key="news:manual").exists())

    def test_people_who_already_came_back_or_stopped_get_nothing(self):
        Post.objects.create(author=self.other, body="Who wants to build a drone?", kind="question")
        Visit.objects.create(workspace=self.member, path="/dashboard/community/", page="community")
        Visit.objects.filter(workspace=self.member).update(started=lagos(1, 7))
        stop = reverse("engage-stop", args=[__import__("django.core.signing", fromlist=["dumps"]).dumps([self.manager.pk, "news"], salt="engage-stop")])
        self.client.post(stop)
        news.activity(lagos(1, 8))
        self.assertFalse(self.news(self.member).exists())
        self.assertFalse(self.news(self.manager).exists())

    def test_notices_count_as_news(self):
        m.Notice.objects.create(workspace=self.member, module="community", kind="community", target=1, event_key="test:1",
                                title="Africoders AI Build Challenge", body="A free online hackathon.", link="/dashboard/community/")
        news.activity(lagos(1, 8))
        email = self.news(self.member).get()
        self.assertTrue(email.subject.startswith("Africoders AI Build Challenge"))
        self.assertIn("For you", email.html)

    def test_people_without_an_account_get_counts_a_setup_button_and_a_stop_link(self):
        intake = ApplicantIntake.objects.create(email="nafisa@example.test", name="Nafisa Sada", requested=timezone.now() - timedelta(days=9))
        RegistrationApproval.objects.create(intake=intake, actor=self.manager, delivery="delivered")
        Post.objects.create(author=self.other, body="A private thought for members only", kind="update")
        news.activity(lagos(1, 8))
        email = Email.objects.get(kind=Email.Kind.NEWS, intake=intake)
        self.assertIn("1 new post from members", email.html)
        self.assertNotIn("private thought", email.html)
        self.assertIn("Set up my account", email.html)
        intake.refresh_from_db()
        self.assertEqual(intake.invite_version, 2)  # The old link had stopped working, so this email carries a new one.
        token = email.html.split("/go/stop/")[1].split("/")[0]
        self.assertContains(self.client.get(reverse("engage-stop", args=[token])), "Stop DigiNorth activity emails?")
        self.client.post(reverse("engage-stop", args=[token]))
        self.assertTrue(OutreachOptOut.objects.filter(email="nafisa@example.test").exists())
        Post.objects.create(author=self.other, body="Another one", kind="update")
        news.activity(lagos(2, 13))
        self.assertEqual(Email.objects.filter(kind=Email.Kind.NEWS, intake=intake).count(), 1)

    def test_the_launch_email_goes_to_everyone_once(self):
        intake = ApplicantIntake.objects.create(email="kene@example.test", name="Kenechukwu Asom", requested=timezone.now())
        RegistrationApproval.objects.create(intake=intake, actor=self.manager, delivery="delivered")
        self.assertEqual(news.launch(dry_run=True, write=lambda line: None), 0)
        self.assertEqual(news.launch(), 4)
        self.assertEqual(news.launch(), 0)
        email = self.news(self.member).get()
        self.assertIn("Community feed", email.html)
        self.assertIn("Member directory", email.html)
        waiting = Email.objects.get(intake=intake)
        self.assertIn("Set up my account", waiting.html)
        self.assertEqual(waiting.subject, "Your DigiNorth account is waiting, and there's a new community space")

    def test_while_activity_emails_are_on_the_reply_email_waits(self):
        Switch.objects.create(key="news", on=True)
        Switch.objects.create(key="replies", on=True)
        lines = []
        jobs.tick(write=lines.append, now=lagos(1, 9))
        self.assertTrue(any(line.startswith("Activity emails written") for line in lines))
        self.assertFalse(any(line.startswith("Reply emails written") for line in lines))

    def test_the_manager_can_preview_it(self):
        self.use(self.manager)
        page = self.client.get(reverse("engage-preview", args=["news"]), {"member": self.member.pk})
        self.assertContains(page, "community space")

    # ---- Browser alerts ----------------------------------------------------------------------------------------------

    def test_alerts_list_new_notices_and_posts_after_what_the_page_saw(self):
        self.assertEqual(self.client.get(reverse("engage-alerts")).status_code, 302)
        self.use(self.member)
        first = self.client.get(reverse("engage-alerts")).json()
        self.assertEqual((first["items"], first["unread"]), ([], 0))
        post = Post.objects.create(author=self.other, body="Pairing on Python tonight?", kind="question")
        own = Post.objects.create(author=self.member, body="My own post", kind="update")
        m.Notice.objects.create(workspace=self.member, module="community", kind="community", target=post.pk, event_key="reply:1",
                                title="Bala replied to you", body="Count me in", link=f"/dashboard/community/post/{post.pk}/")
        data = self.client.get(reverse("engage-alerts"), {"n": first["n"], "p": first["p"]}).json()
        self.assertEqual(data["unread"], 1)
        self.assertEqual([item["title"] for item in data["items"]], ["Bala replied to you", "Bala Fixture posted on DigiNorth"])
        self.assertNotIn(own.body, str(data))
        again = self.client.get(reverse("engage-alerts"), {"n": data["n"], "p": data["p"]}).json()
        self.assertEqual(again["items"], [])

    def test_the_alert_worker_is_served_as_a_script(self):
        response = self.client.get(reverse("engage-alerts-worker"))
        self.assertEqual(response["Content-Type"], "text/javascript; charset=utf-8")
        self.assertContains(response, "notificationclick")

    def test_pages_load_the_alerts_and_offer_them_in_the_bell_menu(self):
        self.use(self.member)
        page = self.client.get(reverse("community-feed"))
        self.assertContains(page, "js/alerts")
        self.assertContains(page, "Turn on browser alerts")

    # ---- About this page --------------------------------------------------------------------------------------------

    def test_about_this_page_is_a_popup_until_dont_show_again(self):
        from config.behaviour.features import set_feature
        set_feature("guide_once", False)   # before Release 1 (its switch-off path); test_release1 covers "opens once"
        self.use(self.member)
        page = self.client.get("/programs/").content.decode()
        self.assertIn('<dialog class="page-guide-pop"', page)
        self.assertIn("data-auto", page)
        self.assertIn("Don't show again", page)
        self.assertNotIn("<details class=\"page-guide\"", page)
        key = page.split('data-page-guide="')[1].split('"')[0]
        self.client.post(reverse("guide-event"), {"kind": "fold", "page": key}, content_type="application/json")
        self.assertIn(key, GuideProgress.objects.get(identity=self.member.identity).folded)
        page = self.client.get("/programs/").content.decode()
        self.assertIn("About this page", page)
        self.assertNotIn("data-auto", page)

    def test_activity_emails_carry_a_one_click_stop_header(self):
        from unittest import mock
        from config.engage import delivery
        intake = ApplicantIntake.objects.create(email="ngozi@example.test", name="Ngozi Obi", requested=timezone.now())
        RegistrationApproval.objects.create(intake=intake, actor=self.manager, delivery="delivered")
        news.launch()
        with override_settings(RESEND_API_KEY="re_test", RESEND_FROM_EMAIL="hello@diginorth.test"), \
                mock.patch("resend.Emails.send", return_value={"id": "re_1"}) as send, mock.patch("time.sleep"):
            delivery.send_pending()
        headers = [call.args[0].get("headers", {}) for call in send.call_args_list]
        self.assertEqual(len(headers), 4)
        self.assertTrue(all(h.get("List-Unsubscribe", "").startswith("<https://diginorth.test/go/stop/") for h in headers))
        stop = [h["List-Unsubscribe"][1:-1] for h in headers if "WyJpbnRha2Ui" in h["List-Unsubscribe"]][0]
        self.client.post(stop.replace("https://diginorth.test", ""))
        self.assertTrue(OutreachOptOut.objects.filter(email="ngozi@example.test").exists())

    def test_nobody_gets_a_pile_of_emails_at_once(self):
        """A new member who has just had their approval and cohort emails gets no weekly summary or activity email on top."""
        from config.engage.models import Email as E
        from config.people.models import Membership
        Membership.objects.update_or_create(identity=self.member.identity, scope=Scope.ECOSYSTEM,
                                            defaults={"status": "active", "activated_at": timezone.now()})
        notice = m.Notice.objects.create(workspace=self.member, module="work", kind="task", target=1, event_key="task:1:assigned",
                                         title="Your DigiNorth cohort and first assignment", body="Week 1", link="/work/")
        m.NotificationEmail.objects.create(notice=notice, recipient=self.member, dedupe_key="t1", status="delivered")
        Post.objects.create(author=self.other, body="Hello from Bala", kind="update")
        # Within three hours of the cohort email: nothing.
        news.activity(timezone.now() + timedelta(minutes=5), force=True)
        jobs.weekly(timezone.now() + timedelta(minutes=5), force=True)
        self.assertFalse(E.objects.filter(workspace=self.member).exists())
        # Later, the activity email has the post but not the notice that already had its own email; still no weekly yet.
        later = timezone.now() + timedelta(hours=4)
        news.activity(later, force=True)
        email = self.news(self.member).get()
        self.assertIn("Hello from Bala", email.html)
        self.assertNotIn("first assignment", email.html)
        jobs.weekly(later, force=True)
        self.assertFalse(E.objects.filter(workspace=self.member, kind="weekly").exists())
