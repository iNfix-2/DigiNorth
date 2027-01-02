"""Web parity for the phone app, stage 1: an app build says what it can draw (X-DN-Supports), and Home is the website's.

Builds already in the stores send no header, so every answer they get must stay as it was.
"""
from datetime import timedelta

from django.test import Client, TestCase, override_settings
from django.utils import timezone

from config.behaviour.features import set_feature
from config.behaviour.models import Event
from config.engage import models as e
from config.mobile.home import ORDER, route_for
from config.mobile import tests as mobile_tests   # not the class itself, or its tests would run twice
from config.people.models import Profile

NEW_BUILD = "home_blocks, first_win, say_hello, something_unknown"


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class AppParity(TestCase):
    setUp = mobile_tests.Mobile.setUp
    login = mobile_tests.Mobile.login
    api = mobile_tests.Mobile.api

    def new_build(self, client):
        client.defaults["HTTP_X_DN_SUPPORTS"] = NEW_BUILD
        return client

    def week1_open(self):
        self.task.due = timezone.now() + timedelta(days=8)
        self.task.save()

    def blocks(self, client):
        return self.api(client, "home")["blocks"]

    def next_card(self, client):
        return next(row for row in self.blocks(client) if row["kind"] == "next")

    # ---- Builds in the stores ----------------------------------------------------------------------------------

    def test_old_build_is_unchanged(self):
        self.week1_open()
        me = self.api(self.a, "me")
        self.assertEqual(me["supports"], [])
        self.assertFalse(me["features"]["first_win"])
        self.assertFalse(me["features"]["say_hello"])
        self.assertTrue(me["features"]["about_you"])
        home = self.api(self.a, "home")
        self.assertNotIn("blocks", home)
        self.assertEqual(home["action"]["kind"], "first-share")
        self.assertEqual(home["action"]["firstTask"], self.task.pk)
        # The new routes are refused to a build that can't draw the card they belong to.
        self.api(self.a, "home/first", {"who": "Students who miss lectures"}, 404)
        self.assertFalse(e.FirstStep.objects.exists())

    # ---- A build that draws the website's Home -----------------------------------------------------------------

    def test_new_build_gets_the_website_home_in_phone_order(self):
        self.week1_open()
        self.new_build(self.a)
        me = self.api(self.a, "me")
        self.assertEqual(me["supports"], ["first_win", "home_blocks", "say_hello"])
        self.assertTrue(me["features"]["first_win"])
        self.assertFalse(me["features"]["week1_next"])      # not declared, so not drawn
        home = self.api(self.a, "home")
        kinds = [row["kind"] for row in home["blocks"]]
        self.assertEqual(kinds, [kind for kind in ORDER if kind in kinds])
        self.assertEqual(kinds[0], "next")
        card = home["blocks"][0]
        self.assertEqual(card["step"], "first-light")
        self.assertEqual(home["action"]["kind"], "first-light")
        self.assertIn("Transport", card["areas"])
        self.assertTrue(any("Students who " in group["taps"] for group in card["starters"]))
        self.assertEqual(card["route"], "")
        for kind in ("activity", "progress", "meeting", "projects", "people"):
            self.assertIn(kind, kinds)
        progress = next(row for row in home["blocks"] if row["kind"] == "progress")
        self.assertEqual(progress["work"]["id"], self.task.pk)
        self.assertTrue(progress["work"]["sections"][0]["route"].startswith(f"draft:{self.task.pk}:"))

    def test_one_sentence_first_step_from_the_app(self):
        self.week1_open()
        self.new_build(self.a)
        self.api(self.a, "home/first", {"who": "Students who", "area": "Transport"}, 422)
        self.api(self.a, "home/first", {"who": "Students who miss lectures when the bus is late", "area": "Transport"})
        step = e.FirstStep.objects.get(workspace=self.member)
        self.assertEqual(step.audience, e.FirstStep.Audience.PRIVATE)
        draft = e.Draft.objects.get(task=self.task)
        self.assertEqual(draft.data["who"], "Students who miss lectures when the bus is late")
        self.assertEqual(draft.data.get("area"), "Transport")
        self.assertFalse(e.Post.objects.exists())     # private until the member chooses to share it
        self.api(self.a, "home/first", {"who": "Another sentence entirely"}, 409)
        card = self.next_card(self.a)
        self.assertEqual(card["step"], "first-saved")
        self.assertIn("miss lectures when the bus is late", card["text"])
        # Sharing it as their hello: their words as they left them, and the first step is now shared as that post.
        self.api(self.a, "home/hello", {"body": card["text"], "wish": "a bus tracker", "first_step": "1"})
        post = e.Post.objects.get(author=self.member)
        self.assertTrue(post.body.endswith("One thing I'd like to learn or build here is a bus tracker."))
        step.refresh_from_db()
        self.assertEqual((step.audience, step.post_id), (e.FirstStep.Audience.COMMUNITY, post.pk))
        self.assertTrue(Event.objects.filter(key=f"post_starter:{post.pk}").exists())

    def test_sharing_a_one_sentence_first_step_later(self):
        # The website's "Share part 1 in Community" refused the one-sentence step: it has no second answer.
        self.week1_open()
        self.new_build(self.a)
        self.api(self.a, "home/first", {"who": "Students who miss lectures when the bus is late"})
        browser = Client()
        browser.force_login(self.member.identity.user)
        response = browser.post("/dashboard/first-step/", {"do": "share"})
        post = e.Post.objects.get(author=self.member)
        self.assertRedirects(response, f"/dashboard/community/post/{post.pk}/", fetch_redirect_response=False)
        self.assertEqual(post.body, "A problem I've noticed\n\nStudents who miss lectures when the bus is late")
        self.assertEqual(e.FirstStep.objects.get(workspace=self.member).post, post)
        # Sharing again changes nothing, from the app too.
        self.api(self.a, "home/first", {"do": "share"}, 409)
        self.assertEqual(e.Post.objects.filter(author=self.member).count(), 1)

    def test_app_shares_a_two_answer_first_step(self):
        self.week1_open()
        self.api(self.a, f"work/{self.task.pk}/first", {"who": "Students", "why": "Miss classes", "audience": "private"})
        self.api(self.a, "home/first", {"do": "share"})
        self.assertIn("Why it matters: Miss classes", e.Post.objects.get(author=self.member).body)

    def test_not_now_and_keep_private(self):
        self.week1_open()
        self.new_build(self.a)
        self.api(self.a, "home/first", {"do": "skip"})
        self.assertTrue(Event.objects.filter(key=f"first_skip:{self.member.pk}:1").exists())
        self.assertNotEqual(self.next_card(self.a)["step"], "first-light")    # put aside until the next visit
        self.api(self.a, "home/first", {"do": "keep"})
        self.assertTrue(Event.objects.filter(key=f"first_keep:{self.member.pk}").exists())

    def test_hello_card_and_not_now(self):
        self.new_build(self.a)
        self.task.delete()                       # no Week 1 open: the hello is the next step
        card = self.next_card(self.a)
        self.assertEqual(card["step"], "hello")
        self.assertTrue(card["text"].startswith("Hi everyone, I'm Learner"))
        self.api(self.a, "home/hello", {"body": "   "}, 422)
        self.api(self.a, "home/hello-skip", {})
        self.assertNotEqual(self.next_card(self.a)["step"], "hello")
        self.assertFalse(e.Post.objects.exists())

    def test_about_you_from_the_app_and_the_website(self):
        self.new_build(self.a)
        about = next(row for row in self.blocks(self.a) if row["kind"] == "about")
        self.assertEqual((about["key"], about["number"], about["total"]), ("level", 1, 3))
        self.api(self.a, "home/about", {"key": "level", "choice": ["Not an option"]}, 422)
        self.api(self.a, "home/about", {"key": "level", "choice": ["200 level", "300 level"]})
        self.assertEqual(Profile.objects.get(identity=self.member.identity).academic_level, "200 level")
        self.api(self.a, "home/about", {"key": "skills", "op": "skip"})
        about = next(row for row in self.blocks(self.a) if row["kind"] == "about")
        self.assertEqual(about["key"], "interests")
        # The website's form still saves through the same code.
        browser = Client()
        browser.force_login(self.member.identity.user)
        response = browser.post("/dashboard/about-you/", {"key": "interests", "choice": ["Hardware"]})
        self.assertEqual(response.status_code, 302)
        self.assertIn("Hardware", Profile.objects.get(identity=self.member.identity).interests)
        self.assertFalse(any(row["kind"] == "about" for row in self.blocks(self.a)))

    def test_switched_off_cards_stay_off(self):
        set_feature("first_win", False)
        set_feature("about_you", False)
        set_feature("say_hello", False)    # with first_win off the website offers the hello before the first step
        self.week1_open()
        self.new_build(self.a)
        kinds = {row["kind"] for row in self.blocks(self.a)}
        self.assertNotIn("about", kinds)
        self.assertEqual(self.next_card(self.a)["step"], "first-share")
        self.assertEqual(self.next_card(self.a)["route"], f"draft:{self.task.pk}:0")
        self.api(self.a, "home/first", {"who": "Students who miss lectures"}, 404)
        self.api(self.a, "home/about", {"key": "level", "choice": ["200 level"]}, 404)

    def test_routes_for_website_links(self):
        self.assertEqual(route_for("/dashboard/community/post/7/"), "thread:7")
        self.assertEqual(route_for("/dashboard/work/draft/5/?step=2"), "draft:5:2")
        self.assertEqual(route_for("/dashboard/work/draft/5/#feedback"), "workitem:5")
        self.assertEqual(route_for("/dashboard/work/draft/5/preview/"), "preview:5")
        self.assertEqual(route_for("/dashboard/projects/9/"), "project:9")
        self.assertEqual(route_for("/dashboard/projects/join/"), "projects")
        self.assertEqual(route_for("/dashboard/learn/step/3/"), "lesson:3")
        self.assertEqual(route_for("/dashboard/learn/mentorship/4/"), "space:4")
        self.assertEqual(route_for("/record/meeting/11/"), "event:11")
        self.assertEqual(route_for("/dashboard/"), "home")
        self.assertEqual(route_for("/nowhere/at/all/"), "")
        self.assertEqual(route_for(""), "")
