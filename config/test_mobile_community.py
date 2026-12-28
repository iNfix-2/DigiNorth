"""Web parity for the phone app, stage 3: Community the website's way (app capability feed_filters).

Builds already in the stores send no X-DN-Supports header, so their list stays newest first with the earlier fields.
"""
from datetime import timedelta

from django.test import TestCase, override_settings
from django.utils import timezone

from config.behaviour.features import set_feature
from config.behaviour.models import Event
from config.engage import community, models as e
from config.engage.templatetags.member_shell import since
from config.mobile import tests as mobile_tests   # not the class itself, or its tests would run twice
from config.operations import models as m

NEW_BUILD = "home_blocks, first_win, say_hello, feed_filters, post_starters, reply_starters"


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class AppCommunity(TestCase):
    setUp = mobile_tests.Mobile.setUp
    login = mobile_tests.Mobile.login
    api = mobile_tests.Mobile.api

    def new_build(self, client, supports=NEW_BUILD):
        client.defaults["HTTP_X_DN_SUPPORTS"] = supports
        return client

    def post(self, author, body, kind="update", days=0, **extra):
        row = e.Post.objects.create(author=author, kind=kind, body=body, **extra)
        if days:
            e.Post.objects.filter(pk=row.pk).update(created=timezone.now() - timedelta(days=days))
        return row

    def three_posts(self):
        pinned = self.post(self.staff, "Welcome to DigiNorth", days=3, pinned=True)
        question = self.post(self.mentor, "How do I start a survey?", kind="question", days=1)
        update = self.post(self.lead, "We met the farmers today")
        return pinned, question, update

    # ---- Builds in the stores ----------------------------------------------------------------------------------

    def test_old_build_keeps_the_newest_first_list(self):
        pinned, question, update = self.three_posts()
        feed = self.api(self.a, "posts")
        self.assertNotIn("filters", feed)
        self.assertEqual([row["id"] for row in feed["items"]], [update.pk, question.pk, pinned.pk])
        self.assertNotIn("pinned", feed["items"][0])
        self.assertNotIn("replyStarters", self.api(self.a, f"posts/{question.pk}"))
        # The old composer's two types only; a starter's name is ignored.
        self.api(self.a, "posts", {"kind": "showcase", "body": "My app"}, 422)
        made = self.api(self.a, "posts", {"kind": "question", "body": "Where do I start?", "starter": "question"})
        self.assertEqual(set(made) - {"ok", "at"}, {"id"})
        self.assertFalse(Event.objects.filter(kind="post_starter").exists())

    # ---- A build that draws the website's feed -----------------------------------------------------------------

    def test_new_build_gets_the_website_filters_and_order(self):
        pinned, question, update = self.three_posts()
        self.new_build(self.a)
        feed = self.api(self.a, "posts")
        self.assertEqual(feed["filters"], [list(row) for row in community.FILTERS])
        self.assertEqual(feed["show"], "foryou")
        # For you has only the question and the pinned post, so it says so and shows everything, pinned first.
        self.assertTrue(feed["thin"])
        self.assertEqual([row["id"] for row in feed["items"]], [pinned.pk, update.pk, question.pk])
        top = feed["items"][0]
        self.assertTrue(top["pinned"])
        self.assertEqual(top["kindLabel"], "Update")
        self.assertEqual(top["role"], "DigiNorth team")
        self.assertEqual(top["when"], since(e.Post.objects.get(pk=pinned.pk).created))
        self.assertEqual(feed["items"][2]["kindLabel"], "Question")
        self.assertEqual((feed["page"], feed["pages"]), (1, 1))
        # Needs an answer: questions first; an older email's ?show=questions means the same.
        answer = self.api(self.a, "posts?show=answer")
        self.assertEqual(answer["show"], "answer")
        self.assertEqual(answer["items"][0]["id"], question.pk)
        self.assertEqual(self.api(self.a, "posts?show=questions")["show"], "answer")
        self.assertEqual(self.api(self.a, "posts?show=nonsense")["show"], "foryou")
        # Once someone else replies, the question no longer needs an answer.
        self.api(self.b, f"posts/{update.pk}/reply", {"body": "Well done"})
        self.api(self.c, f"posts/{question.pk}/reply", {"body": "Start with five people"})
        self.assertNotIn(question.pk, [row["id"] for row in self.api(self.a, "posts?show=answer")["items"]])
        mine = self.api(self.a, "posts?show=mine")
        self.assertEqual(mine["items"], [])
        self.assertIn("starter", mine)

    def test_pages_of_fifteen(self):
        for number in range(17):
            self.post(self.mentor, f"Update {number}")
        self.new_build(self.a)
        first = self.api(self.a, "posts?show=all")
        self.assertEqual((len(first["items"]), first["page"], first["pages"]), (15, 1, 2))
        second = self.api(self.a, "posts?show=all&page=2")
        self.assertEqual((len(second["items"]), second["page"]), (2, 2))
        self.assertEqual(second["items"][-1]["body"], "Update 0")

    def test_quiet_feed_offers_the_next_meeting_never_an_invented_post(self):
        self.new_build(self.a)
        empty = self.api(self.a, "posts")
        self.assertEqual(empty["items"], [])
        self.assertIsNone(empty["starter"])
        starts = timezone.now() + timedelta(days=2)
        meeting = m.Meeting.objects.create(scope=self.scope, created_by=self.staff, title="Saturday get-together",
                                           purpose="Meet.", starts=starts, ends=starts + timedelta(hours=1),
                                           status=m.Meeting.Status.SCHEDULED, audience=m.Meeting.Audience.SCOPE)
        starter = self.api(self.a, "posts")["starter"]
        self.assertEqual(starter["route"], f"event:{meeting.pk}")
        self.assertEqual((starter["tag"], starter["title"], starter["label"]),
                         ("Next get-together", "Saturday get-together", "See the details"))
        self.assertFalse(e.Post.objects.exists())

    def test_post_starters_and_the_hello(self):
        self.new_build(self.a)
        starters = self.api(self.a, "posts")["starters"]
        self.assertEqual([row["key"] for row in starters], ["hello", "question", "learning", "teammate"])
        self.assertTrue(starters[0]["text"].startswith("Hi everyone"))
        made = self.api(self.a, "posts", {"kind": "update", "body": "Hi everyone, I'm Learner.", "starter": "hello",
                                          "wish": "a bus tracker for my department."})
        self.assertEqual(made["message"], "Posted. People will see it on the feed, and you'll get a notice when someone replies.")
        post = e.Post.objects.get(pk=made["id"])
        self.assertEqual(post.body, "Hi everyone, I'm Learner. One thing I'd like to learn or build here is a bus tracker for my department.")
        self.assertTrue(Event.objects.filter(key=f"post_starter:{post.pk}", detail="hello").exists())
        # Say hello is only for someone who has never posted.
        self.assertNotIn("hello", [row["key"] for row in self.api(self.a, "posts")["starters"]])
        # A build that can't draw them, or the switch off, gets none.
        self.new_build(self.b, "feed_filters")
        self.assertEqual(self.api(self.b, "posts")["starters"], [])
        set_feature("post_starters", False)
        self.assertEqual(self.api(self.a, "posts")["starters"], [])

    def test_composer_types_projects_and_the_websites_reasons(self):
        self.new_build(self.a)
        showcase = self.api(self.a, "posts", {"kind": "showcase", "body": "Here is my first app"})["id"]
        self.assertEqual(e.Post.objects.get(pk=showcase).get_kind_display(), "Show and tell")
        self.api(self.a, "posts", {"kind": "entry", "body": "Sneaky"}, 422)
        stage = m.ProjectStage.objects.create(scope=self.scope, name="Prototype", position=100)
        project = m.Project.objects.create(scope=self.scope, title="Farm sensors", objectives="Sensors for farms.", stage=stage,
                                           lead=self.lead, created_by=self.staff)
        refused = self.api(self.a, "posts", {"kind": "update", "body": "Our sensors work", "project": str(project.pk)}, 422)
        self.assertEqual(refused["error"], "You can post updates only for projects you're part of.")
        self.assertEqual(self.api(self.a, "posts")["projects"], [])
        self.new_build(self.c)
        self.assertEqual(self.api(self.c, "posts")["projects"], [{"id": project.pk, "title": "Farm sensors"}])
        made = self.api(self.c, "posts", {"kind": "update", "body": "Our sensors work", "project": str(project.pk)})["id"]
        row = e.Post.objects.get(pk=made)
        self.assertEqual((row.kind, row.project_id), ("project", project.pk))
        listed = next(item for item in self.api(self.a, "posts?show=projects")["items"] if item["id"] == made)
        self.assertEqual(listed["project"], {"id": project.pk, "title": "Farm sensors", "following": False})
        self.assertEqual(listed["kindLabel"], "Project update")

    def test_thread_reply_starters_and_this_helped(self):
        question = self.post(self.member, "How do I interview farmers?", kind="question")
        self.new_build(self.a)
        self.new_build(self.b)
        self.assertEqual(self.api(self.b, f"posts/{question.pk}")["replyStarters"], [])   # switch off on live
        set_feature("reply_starters", True)
        starts = self.api(self.b, f"posts/{question.pk}")["replyStarters"]
        self.assertEqual([row["label"] for row in starts], [label for label, _ in community.REPLY_STARTERS])
        bare = self.api(self.b, f"posts/{question.pk}/reply", {"body": "Have you tried "}, 422)
        self.assertEqual(bare["error"], "Finish the sentence in your own words, then post it.")
        first = self.api(self.b, f"posts/{question.pk}/reply", {"body": "Have you tried visiting on market day?"})
        self.assertTrue(first["message"].startswith("Thanks. ") and first["message"].endswith(" will get a notice that you replied."))
        self.assertEqual(self.api(self.c, f"posts/{question.pk}/reply", {"body": "Ask about prices"})["message"], "Reply posted.")
        thread = self.api(self.a, f"posts/{question.pk}")["items"][0]
        self.assertEqual(thread["count"], 2)
        reply = thread["comments"][0]
        self.assertEqual((reply["useful"], reply["canMarkUseful"]), (False, True))
        self.assertEqual(reply["when"], "Just now")
        self.assertTrue(Event.objects.filter(key=f"reply_seen:{question.pk}").exists())
        # Only the person who asked can say a reply helped, and the replier is told once.
        self.api(self.c, f"posts/{question.pk}/useful", {"comment": str(reply["id"]), "on": "yes"}, 403)
        done = self.api(self.a, f"posts/{question.pk}/useful", {"comment": str(reply["id"]), "on": "yes"})
        self.assertEqual((done["useful"], done["message"]), (True, "Marked as useful. They'll be told."))
        self.api(self.a, f"posts/{question.pk}/useful", {"comment": str(reply["id"]), "on": "yes"})
        self.assertEqual(m.Notice.objects.filter(workspace=self.mentor, event_key=f"engage:useful:{reply['id']}").count(), 1)
        self.assertTrue(self.api(self.a, f"posts/{question.pk}")["items"][0]["comments"][0]["useful"])
        self.assertFalse(self.api(self.a, f"posts/{question.pk}/useful", {"comment": str(reply["id"]), "on": "no"})["useful"])

    def test_mute_and_deleting_your_own(self):
        mine = self.post(self.member, "My first post")
        theirs = self.post(self.mentor, "Their post")
        self.new_build(self.a)
        self.assertTrue(self.api(self.a, f"posts/{theirs.pk}/mute", {"on": "yes"})["muted"])
        self.assertTrue(self.api(self.a, f"posts/{theirs.pk}")["items"][0]["muted"])
        self.assertFalse(self.api(self.a, f"posts/{theirs.pk}/mute", {"on": "no"})["muted"])
        reply = self.api(self.a, f"posts/{theirs.pk}/reply", {"body": "Nice"})["id"]
        other = self.api(self.b, f"posts/{theirs.pk}/reply", {"body": "Thanks"})["id"]
        self.api(self.a, f"posts/{theirs.pk}/delete-reply", {"comment": str(other)}, 404)
        self.assertEqual(self.api(self.a, f"posts/{theirs.pk}/delete-reply", {"comment": str(reply)})["message"],
                         "Your reply was deleted.")
        self.assertFalse(e.Comment.objects.filter(pk=reply).exists())
        self.api(self.a, f"posts/{theirs.pk}/delete", {}, 404)
        self.assertEqual(self.api(self.a, f"posts/{mine.pk}/delete", {})["message"], "Your post was deleted.")
        self.assertFalse(e.Post.objects.filter(pk=mine.pk).exists())
        self.assertTrue(e.Post.objects.filter(pk=theirs.pk).exists())

    def test_cheer_tells_the_author_once_from_any_build(self):
        theirs = self.post(self.mentor, "Their post")
        for on in ("yes", "no", "yes"):
            self.api(self.a, f"posts/{theirs.pk}/cheer", {"on": on})
        notices = m.Notice.objects.filter(workspace=self.mentor, event_key=f"community:cheer:{theirs.pk}:{self.member.pk}")
        self.assertEqual(notices.count(), 1)
        self.assertTrue(notices.get().title.endswith("cheered your post"))
        mine = self.post(self.member, "Mine")
        self.api(self.a, f"posts/{mine.pk}/cheer", {"on": "yes"})
        self.assertFalse(m.Notice.objects.filter(workspace=self.member, target=mine.pk).exists())
        self.new_build(self.a)
        row = next(item for item in self.api(self.a, "posts?show=all")["items"] if item["id"] == theirs.pk)
        self.assertEqual((row["cheers"], row["cheered"]), (1, True))

    def test_hidden_replies_stay_out_of_the_app(self):
        theirs = self.post(self.mentor, "Their post")
        e.Comment.objects.create(post=theirs, author=self.lead, body="Rude", hidden=timezone.now())
        e.Comment.objects.create(post=theirs, author=self.lead, body="Kind")
        row = self.api(self.new_build(self.a), f"posts/{theirs.pk}")["items"][0]
        self.assertEqual(row["count"], 1)
        self.assertEqual([c["body"] for c in row["comments"]], ["Kind"])
