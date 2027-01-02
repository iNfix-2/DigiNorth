import time
from datetime import timedelta
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4

from django.test import TestCase, Client, override_settings
from django.utils import timezone

from config.test_people import workspace
from config.accounts.models import Role, Scope
from config.people.models import Membership, ApplicantIntake, ProgramReference
from config.operations import models as m
from config.learning import services as s, models as l
from config.engage import models as e, points
from .models import Studio, Revision, DeviceSession
from .studio import lookup

ROOT = "/api/mobile/v1/"


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class Mobile(TestCase):
    def setUp(self):
        self.scope = Scope.ECOSYSTEM
        self.member, self.mentor, self.lead, self.reviewer = [
            workspace(name, Role.MEMBER, self.scope)
            for name in ("learner", "mentor", "lead", "reviewer")
        ]
        self.staff = workspace("manager", Role.MANAGEMENT, self.scope)
        for w in (self.member, self.mentor, self.lead, self.reviewer):
            Membership.objects.update_or_create(
                identity=w.identity, scope=self.scope, defaults={"status": "active"}
            )
        self.a, self.b, self.c, self.r = [
            self.login(w.identity.email)
            for w in (self.member, self.mentor, self.lead, self.reviewer)
        ]
        self.task = m.Task.objects.create(
            scope=self.scope,
            created_by=self.staff,
            title="Week 1 problem map",
            assignee=self.member,
            reviewer=self.reviewer,
            due=timezone.now() + timedelta(days=2),
            status="assigned",
        )

    def login(self, email, password="unused-test-password"):
        client = Client(enforce_csrf_checks=True)
        token = self.api(
            client,
            "login",
            {"email": email, "password": password, "platform": "android"},
        )["token"]
        client.defaults["HTTP_AUTHORIZATION"] = "Bearer " + token
        return client

    def api(self, c, path, data=None, status=200, key=None):
        response = (
            c.get(ROOT + path)
            if data is None
            else c.post(
                ROOT + path,
                data,
                content_type="application/json",
                HTTP_IDEMPOTENCY_KEY=str(key or uuid4()),
            )
        )
        self.assertEqual(response.status_code, status, (path, response.content[:300]))
        return response.json()

    def test_intake_and_web_activation(self):
        personal = {
            "full_name": "Test Person",
            "email": "person@example.test",
            "phone": "+234 800 1234567",
            "institution": "KASU",
            "field": "Engineering",
            "current_status": "__write_in__",
            "current_status_other": "Researcher",
            "consent": "on",
        }
        c = Client()
        self.api(c, "registration")
        self.api(c, "registration", {}, 422)
        with (
            patch(
                "config.people.intake.deliver_email", return_value={"id": "stub"}
            ) as mail,
            self.captureOnCommitCallbacks(execute=True),
        ):
            self.api(c, "registration", personal)
        path = urlsplit(mail.call_args.args[3].split()[-1]).path
        password = "Fixture-passphrase-94753"
        self.assertEqual(
            c.post(path, {"password1": password, "password2": password}).status_code,
            302,
        )
        phone = self.login(personal["email"], password)
        for step, data in [
            ("interests", {"interests": ["Idea development"]}),
            ("idea", {"skip": "later"}),
            (
                "commitment",
                {
                    "motivation": "Collaborate",
                    "hours": 4,
                    "availability": "Flexible",
                    "mode": "Hybrid",
                    "processing": "on",
                    "guidelines": "on",
                    "updates": "no",
                    "goals": "Build",
                    "contribution": "Testing",
                    "activities": ["Community events"],
                    "beginner_support": "Guidance",
                },
            ),
            ("review", {"confirm": "yes"}),
        ]:
            current = self.api(phone, "application")
            self.assertEqual(current["step"], step)
            if step == "review":
                self.assertEqual(current["fields"], [])
            self.api(
                phone, "application/" + step, {**data, "version": current["version"]}
            )
        receipt = self.api(phone, "application")
        self.assertEqual(receipt["status"], "Submitted")
        self.assertEqual(ApplicantIntake.objects.count(), 1)
        self.assertEqual(c.get("/dashboard/application/").status_code, 200)

    def test_phone_stays_signed_in_while_it_is_used(self):
        row = DeviceSession.objects.get(user=self.member.identity.user)
        days = lambda: (DeviceSession.objects.get(pk=row.pk).expires - timezone.now()) / timedelta(days=1)
        self.assertAlmostEqual(days(), 30, delta=0.01)
        # Used near the end: 30 days again. A session from before this change is renewed the same way.
        DeviceSession.objects.filter(pk=row.pk).update(expires=timezone.now() + timedelta(hours=2))
        self.api(self.a, "me")
        self.assertAlmostEqual(days(), 30, delta=0.01)
        # Not used for 30 days: signed out, and using it then does not bring it back.
        DeviceSession.objects.filter(pk=row.pk).update(expires=timezone.now() - timedelta(seconds=1))
        self.api(self.a, "me", status=401)
        self.assertLess(days(), 0)
        # Browsers keep the short, fixed limit.
        self.api(Client(), "login", {"email": self.mentor.identity.email, "password": "unused-test-password", "platform": "web"})
        web = DeviceSession.objects.get(platform="web")
        self.assertLess(web.expires, timezone.now() + timedelta(hours=12, seconds=1))
        web.renew(timezone.now() + timedelta(hours=6))
        self.assertLess(web.expires, timezone.now() + timedelta(hours=12, seconds=1))
        # A new password still signs every phone out.
        user = self.lead.identity.user
        user.set_password("another-test-password")
        user.save()
        self.api(self.c, "me", status=401)

    def test_auth_and_revocation(self):
        c = Client()
        c.force_login(self.member.identity.user)
        self.api(c, "me", status=401)
        self.api(self.a, "home")
        self.api(self.a, "device", {"token": "fake"})
        self.api(self.a, "logout", {})
        self.api(self.a, "me", status=401)
        self.assertFalse(DeviceSession.objects.filter(push_token="fake").exists())
        self.mentor.active = False
        self.mentor.save()
        self.api(self.b, "work", status=403)

    def test_home_first_step_private_and_web_resume(self):
        from config.behaviour.features import set_feature
        set_feature("first_win", False)   # the web resume before the plan's first win; test_plan covers the offer to share
        self.task.due = timezone.now() + timedelta(days=8)
        self.task.save()
        action = self.api(self.a, "home")["action"]
        self.assertEqual(action["firstTask"], self.task.pk)
        path = f"work/{self.task.pk}/first"
        data = {"who": "Students", "why": "Miss classes"}
        self.api(self.a, path, data, 422)
        self.api(self.a, path, {**data, "audience": "public"}, 422)
        self.api(self.b, path, {**data, "audience": "community"}, 404)
        self.assertFalse(e.FirstStep.objects.exists())
        self.api(self.a, path, {**data, "audience": "private"})
        self.assertFalse(e.Post.objects.exists())
        self.assertEqual(e.Draft.objects.get(task=self.task).data["who"], "Students")
        self.api(self.a, path, {**data, "audience": "community"}, 409)
        self.assertFalse(e.Post.objects.exists())
        browser = Client()
        browser.force_login(self.member.identity.user)
        self.assertEqual(browser.get("/dashboard/").context["home"]["action"]["kind"], "draft")

    def test_first_step_community_is_atomic_and_replay_safe(self):
        path = f"work/{self.task.pk}/first"
        data = {"who": "Students", "why": "Delay", "audience": "community"}
        with patch("config.engage.first_step.share", return_value=None):
            self.api(self.a, path, data, 409)
        self.assertFalse(e.FirstStep.objects.exists())
        self.assertFalse(e.Draft.objects.filter(task=self.task).exists())
        key = uuid4()
        self.api(self.a, path, data, key=key)
        self.assertTrue(self.api(self.a, path, data, key=key)["replayed"])
        self.assertEqual(e.FirstStep.objects.get().post, e.Post.objects.get())
        self.assertIn("Students", e.Post.objects.get().body)

    def test_first_step_does_not_overwrite_existing_work(self):
        t = f"work/{self.task.pk}"
        self.api(self.a, t + "/save", {"version": self.api(self.a, t)["version"], "who": "From web"})
        self.api(self.a, t + "/first", {"who": "Phone", "why": "Delay", "audience": "community"}, 409)
        self.assertEqual(e.Draft.objects.get().data["who"], "From web")
        self.assertFalse(e.Post.objects.exists())

    @patch("config.engage.questions.is_on", return_value=True)
    def test_starter_question_without_project(self, enabled):
        q = e.Question.objects.create(owner=self.lead, created_by=self.lead, prompt="What changed?", status="open")
        path = f"questions/{q.pk}"
        self.assertEqual(self.api(self.a, path)["prompt"], q.prompt)
        self.api(self.a, path, {"text": "   "}, 422)
        self.api(self.a, path, {"text": "More buses"})
        self.assertEqual(self.api(self.a, path)["response"], "More buses")
        self.assertEqual(self.api(self.b, path)["response"], "")
        q.status = "closed"
        q.save()
        self.api(self.b, path, status=404)
        self.api(self.a, path, {"text": "late"}, 409)
        self.assertFalse(self.api(self.a, path)["open"])

    def test_home_personalisation_and_section_counts(self):
        from config.people.models import Profile
        from config.dashboard.member_home import unanswered_post

        program = ProgramReference.objects.create(name="Foundations", scope=self.scope)
        Membership.objects.filter(identity=self.member.identity).update(program=program)
        Profile.objects.update_or_create(identity=self.member.identity, defaults={"photo": b"photo"})
        me = self.api(self.a, "me")
        self.assertEqual(me["program"], "Foundations")
        self.assertEqual(me["photo"], "cGhvdG8=")
        self.assertIsNone(self.api(self.b, "me")["photo"])
        item = self.api(self.a, "work")["items"][0]
        self.assertEqual(item["progress"], [0, 3])
        self.assertFalse(e.Draft.objects.filter(author=self.member).exists())
        other = e.Post.objects.create(author=self.mentor, kind="question", body="A long question " * 12)
        e.Post.objects.create(author=self.member, kind="question", body="Mine")
        self.assertEqual(unanswered_post(self.member), other)

    def test_post_picture_follows_community_visibility(self):
        import base64
        from io import BytesIO
        from PIL import Image

        picture = BytesIO()
        Image.new("RGB", (970, 610), "navy").save(picture, format="JPEG")
        raw = picture.getvalue()
        post = e.Post.objects.create(author=self.mentor, kind="update", body="Picture", image=raw)
        plain = e.Post.objects.create(author=self.member, kind="update", body="Text")
        rows = {row["id"]: row for row in self.api(self.a, "posts")["items"]}
        self.assertTrue(rows[post.pk]["has_image"])
        self.assertFalse(rows[plain.pk]["has_image"])
        self.assertNotIn("jpeg", rows[post.pk])
        path = f"posts/{post.pk}/picture"
        response = self.a.get(ROOT + path)
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertEqual(base64.b64decode(response.json()["jpeg"]), raw)
        result = self.api(self.a, path + "?size=thumb")
        thumb = base64.b64decode(result["jpeg"])
        self.assertLessEqual(len(thumb), 64 * 1024)
        with Image.open(BytesIO(thumb)) as image:
            self.assertEqual(image.format, "JPEG")
            self.assertEqual(image.width, 480)
            self.assertLess(image.height, image.width)

        self.api(Client(), path, status=401)
        self.api(self.a, f"posts/{plain.pk}/picture", status=404)
        post.hidden = timezone.now()
        post.save(update_fields=["hidden"])
        self.api(self.a, path, status=404)
        self.api(self.a, path + "?size=thumb", status=404)

    def test_work_to_community(self):
        t = f"work/{self.task.pk}"
        d = self.api(self.a, t)
        self.api(self.b, t, status=404)
        self.api(
            self.a,
            t + "/save",
            {"version": d["version"], "who": "Students", "why": "Delays"},
        )
        self.assertFalse(e.Post.objects.exists())
        self.assertEqual(e.Draft.objects.get(task=self.task).data["who"], "Students")
        self.api(
            self.a, t + "/save", {"version": d["version"], "who": "overwrite"}, 409
        )
        data = {"version": self.api(self.a, t)["version"], "confirm": "yes"}
        key = uuid4()
        post = self.api(self.a, t + "/share", data, key=key)["id"]
        self.assertTrue(self.api(self.a, t + "/share", data, key=key)["replayed"])
        self.api(self.a, t + "/share", {**data, "version": 0}, 409, key=key)
        self.api(self.b, f"posts/{post}/reply", {"body": "Measure a queue"})
        self.assertEqual(self.api(self.a, f"posts/{post}")["items"][0]["count"], 1)
        self.api(self.a, t + "/save", {**data, "who": "private edit"})
        self.assertNotIn("private edit", e.Post.objects.get().body)
        self.assertEqual(
            m.Notice.objects.filter(workspace=self.member, target=post).count(), 1
        )

    def test_mentorship(self):
        program = ProgramReference.objects.create(scope=self.scope, name="Test")
        version = m.ProgramVersion.objects.create(
            program=program, number=1, active=True, objectives="Build."
        )
        track = m.Track.objects.create(version=version, name="Web")
        step = l.LearningStep.objects.create(
            track=track, position=1, title="HTML", status="approved"
        )
        self.api(
            self.a,
            "learning/plan",
            {"track": track.pk, "level": "beginner", "hours": 3},
        )
        self.api(
            self.a, "learning/ask", {"goal": "Learn to build an app", "when": "Friday"}
        )
        s.answer_invite(self.mentor, True, tracks=[track])
        match = s.propose(self.staff, l.MentorshipRequest.objects.get(), self.mentor)
        path = f"mentorships/{match.pk}"
        self.api(self.a, path, status=404)
        self.api(self.b, path + "/answer", {"decision": "accept"})
        self.api(self.a, "learning/complete", {"step": step.pk, "note": "private"})
        self.api(self.a, path + "/entry", {"kind": "question", "body": "Can we talk?"})
        self.api(self.b, path + "/entry", {"kind": "note", "body": "Yes"})
        from base64 import b64decode
        from io import BytesIO
        from PIL import Image
        from config.people.models import Profile

        original = BytesIO()
        Image.effect_noise((384, 384), 80).convert("RGB").save(
            original, format="JPEG", quality=100,
        )
        raw = original.getvalue()
        self.assertGreater(len(raw), 128 * 1024)
        Profile.objects.update_or_create(
            identity=self.mentor.identity, defaults={"photo": raw},
        )
        own = self.api(self.b, "me")["photo"]
        with Image.open(BytesIO(b64decode(own))) as thumbnail:
            self.assertLessEqual(max(thumbnail.size), 128)
        snapshot = self.api(self.a, path)
        self.assertEqual(snapshot["photo"], own)
        listed = next(item for item in self.api(self.a, "mentorships")["items"] if item["id"] == match.pk)
        self.assertEqual(listed["photo"], own)
        messages = snapshot["entries"]
        self.assertEqual(len(messages), 3)
        poll = path + "?revision=" + snapshot["revision"]
        same = self.api(self.a, poll)
        self.assertTrue(same["unchanged"])
        self.assertNotIn("entries", same)
        self.assertNotIn("where", same)
        self.api(self.c, poll, status=404)
        other = self.api(self.b, poll)
        self.assertNotEqual(snapshot["revision"], other["revision"])
        self.assertTrue(other["mentor"])
        self.assertTrue(other["entries"][-1]["mine"])
        self.api(self.b, path + "/entry", {"kind": "plan", "body": "Test again"})
        changed = self.api(self.a, poll)
        self.assertNotEqual(changed["revision"], snapshot["revision"])
        self.assertEqual(changed["entries"][-1]["body"], "Test again")
        self.assertNotIn("private", str(messages))
        # The quick check follows new messages and meetings, keeps to the pair, and reveals no text.
        pulse = path + "/pulse"
        before = self.api(self.a, pulse)
        self.assertEqual(set(before), {"ok", "at", "mark"})
        self.assertEqual(before["mark"], self.api(self.a, path)["mark"])
        self.assertEqual(before["mark"], self.api(self.a, pulse)["mark"])
        self.api(self.b, path + "/entry", {"kind": "note", "body": "One more"})
        after = self.api(self.a, pulse)["mark"]
        self.assertNotEqual(after, before["mark"])
        self.api(self.b, path + "/meeting", {"when": "2030-01-02T10:00", "where": "Library"})
        self.assertNotEqual(self.api(self.a, pulse)["mark"], after)
        self.api(self.c, pulse, status=404)
        self.api(Client(), pulse, status=401)
        # Checking leaves message notices unread. Reading the conversation clears them, and only these.
        notices = m.Notice.objects.filter(workspace=match.learner, read=None)
        entry_notices = notices.filter(event_key__startswith="engage:learn:entry:")
        others = notices.exclude(event_key__startswith="engage:learn:entry:").count()
        self.assertTrue(entry_notices.exists())
        self.api(self.a, path)
        self.assertFalse(entry_notices.exists())
        self.assertEqual(notices.count(), others)
        with patch.object(s, "ENTRIES_PER_HOUR", 1):
            self.api(self.b, path + "/entry", {"kind": "note", "body": "Too many"}, 422)
        changed = self.api(self.a, path)
        e.DirectoryChoice.objects.update_or_create(workspace=self.mentor, defaults={"hidden": True})
        hidden = self.api(self.a, path + "?revision=" + changed["revision"])
        self.assertIsNone(hidden["photo"])
        self.assertNotEqual(hidden["revision"], changed["revision"])
        listed = next(item for item in self.api(self.a, "mentorships")["items"] if item["id"] == match.pk)
        self.assertIsNone(listed["photo"])
        self.assertEqual(self.api(self.b, "me")["photo"], own)
        self.api(Client(), path, status=401)
        self.api(self.c, path, status=404)
        self.api(self.b, path + "/end", {"reason": "Finished"})
        self.api(self.a, path + "/pulse", status=404)
        self.api(self.a, poll, status=404)
        self.api(self.a, path + "/entry", {"kind": "note", "body": "late"}, 404)

    def project(self, kind):
        stage = m.ProjectStage.objects.create(
            scope=self.scope, name="Build", position=100
        )
        x = m.Project.objects.create(
            scope=self.scope,
            created_by=self.staff,
            lead=self.lead,
            title="Campus Shuttle" if kind == "shuttle" else "Research",
            stage=stage,
        )
        Studio.objects.create(
            project=x, kind=kind, reviewer=self.reviewer, brief="Build and test"
        )
        e.Opening.objects.create(project=x, opened_by=self.lead)
        path = f"studio/{x.pk}"
        self.api(self.a, path, status=403)
        self.api(self.a, f"projects/{x.pk}/ask", {"message": "Ready"})
        req = e.JoinRequest.objects.get()
        self.api(self.b, f"projects/{x.pk}/accept", {"request": req.pk}, 403)
        self.api(self.c, f"projects/{x.pk}/accept", {"request": req.pk})
        self.assertTrue(self.api(self.a, "projects")["items"][0]["joined"])

        def edit(op, status=200, **data):
            return self.api(
                self.a,
                path + "/" + op,
                {"version": self.api(self.a, path)["version"], **data},
                status,
            )

        edit("research", need="need", finding="private", criterion="safe")
        if kind == "shuttle":
            data = {
                "from": "A",
                "to": "B",
                "time0": "15:30",
                "time1": "16:15",
                "time2": "17:00",
                "time3": "18:30",
            }
            edit("build", 422, **{**data, "time1": "15:31"})
            edit("build", **data)
            line = self.api(self.a, path)["draft"]["product"]
            self.assertEqual(lookup(line, "15:31")["wait"], 44)
            self.assertEqual(lookup(line, "16:15")["wait"], 0)
            self.assertEqual(lookup(line, "18:30")["wait"], 0)
            self.assertEqual(lookup(line, "18:31")["tomorrow"], "15:30")
            edit("test", check="between")
            edit("test", check="after")
            edit("build", **{**data, "to": "C"})
            edit("submit", 409, summary="test", confirm="yes")
            edit("test", check="between")
            edit("test", check="after")
        else:
            edit("build", report="Public report")
        edit("submit", summary="Built", confirm="yes")
        v = Revision.objects.get()
        self.api(self.c, f"reviews/{v.pk}/approve", {"feedback": "No"}, 404)
        self.api(self.r, f"reviews/{v.pk}/changes", {"feedback": "Improve this"})
        edit("submit", summary="Revised", confirm="yes")
        self.api(self.r, f"reviews/{v.pk}/approve", {"feedback": "stale"}, 409)
        latest = Revision.objects.latest("number")
        self.api(self.r, f"reviews/{latest.pk}/approve", {"feedback": "Good"})
        edit("finish", reflection="Private reflection")
        self.assertEqual(e.PortfolioEntry.objects.get().visibility, "private")
        show = f"showcase/{latest.work_id}"
        self.api(self.b, show, status=404)
        edit("visibility", publish="yes")
        self.assertNotIn("private", str(self.api(self.b, show)).lower())
        edit("visibility", publish="no")
        self.api(self.b, show, status=404)
        edit("visibility", publish="yes")
        self.assertEqual(points.posts_for(self.mentor).count(), 1)
        x.roster.update(ended=timezone.now())
        self.assertFalse(points.posts_for(self.mentor).exists())
        self.api(self.b, show, status=404)

    def test_shuttle(self):
        self.project("shuttle")

    def test_report(self):
        self.project("report")

    def test_discreet_push_dedup_and_web_read(self):
        from config.mobile.management.commands import mobile_push
        from config.engage.alerts import waiting

        self.api(self.a, "device", {"token": "fictional-test-token"})
        now = timezone.now()
        notice = m.Notice.objects.create(
            workspace=self.member,
            event_key="community:comment:test",
            kind="community",
            target=1,
            module="community",
            title="New reply",
        )
        with (
            patch.object(mobile_push, "quiet", return_value=False),
            patch.object(mobile_push, "send") as send,
        ):
            self.assertEqual(mobile_push.deliver(now), 1)
            self.assertEqual(mobile_push.deliver(now), 0)
            self.assertEqual(send.call_count, 1)
            self.assertEqual(waiting(self.member, now + timedelta(minutes=20))[0], [])
            self.api(self.a, f"notices/{notice.pk}", {})
            self.assertTrue(m.Notice.objects.get(pk=notice.pk).read)

    def test_report_block_and_unblock(self):
        from config.engage import community, points

        ours = e.Post.objects.create(author=self.member, body="My own post")
        theirs = e.Post.objects.create(author=self.mentor, body="Something unkind")
        reply = e.Comment.objects.create(post=ours, author=self.mentor, body="An unkind reply")
        shown = lambda c: [x["id"] for x in self.api(c, "posts")["items"]]
        self.assertIn(theirs.pk, shown(self.a))

        self.api(self.a, "report", {"kind": "post", "id": theirs.pk, "reason": "nonsense"}, 422)
        self.api(self.a, "report", {"kind": "post", "id": ours.pk, "reason": "scam"}, 422)
        self.api(self.a, "report", {"kind": "post", "id": theirs.pk, "reason": "child", "details": "Please look"})
        mail = m.SharedMail.objects.get()
        self.assertEqual((mail.folder, mail.address, mail.unread), ("inbox", self.member.identity.email, True))
        self.assertTrue(mail.subject.startswith("URGENT"))
        for part in ("Something unkind", "Please look", self.mentor.identity.email):
            self.assertIn(part, mail.body)

        self.api(self.a, "block", {"kind": "comment", "id": reply.pk})
        self.assertNotIn(theirs.pk, shown(self.a))
        self.assertNotIn(ours.pk, shown(self.b))
        self.assertIn(ours.pk, shown(self.c))
        thread = self.api(self.a, f"posts/{ours.pk}")["items"][0]
        self.assertEqual((thread["count"], thread["comments"]), (0, []))
        self.api(self.b, f"posts/{ours.pk}/reply", {"body": "Still here"}, 404)
        # The website's feed follows the same choice, and the team still sees everything.
        self.assertFalse(points.posts_for(self.member).filter(pk=theirs.pk).exists())
        self.assertEqual(community.feed_rows(self.member, points.posts_for(self.member).filter(pk=ours.pk))[0].shown_comments, [])
        self.assertTrue(points.posts_for(self.staff).filter(pk=theirs.pk).exists())
        # Two people in someone else's conversation aren't told about each other's replies.
        open_post = e.Post.objects.create(author=self.lead, body="Open question")
        community.add_reply(open_post, self.member, "First reply")
        later = community.add_reply(open_post, self.mentor, "Second reply")
        self.assertFalse(m.Notice.objects.filter(workspace=self.member, event_key__startswith=f"community:comment:{later.pk}:").exists())
        self.assertTrue(m.Notice.objects.filter(workspace=self.lead, event_key__startswith=f"community:comment:{later.pk}:").exists())

        rows = self.api(self.a, "blocks")["items"]
        self.assertEqual(len(rows), 1)
        self.api(self.b, "unblock", {"id": rows[0]["id"]})
        self.assertNotIn(theirs.pk, shown(self.a))
        self.api(self.a, "unblock", {"id": rows[0]["id"]})
        self.assertIn(theirs.pk, shown(self.a))

    def test_blocking_ends_a_mentorship_without_saying_why(self):
        program = ProgramReference.objects.create(scope=self.scope, name="Safety")
        version = m.ProgramVersion.objects.create(program=program, number=1, active=True, objectives="Build.")
        track = m.Track.objects.create(version=version, name="Safety")
        asked = l.MentorshipRequest.objects.create(learner=self.member, track=track, goal="Build")
        match = l.Mentorship.objects.create(request=asked, mentor=self.mentor, learner=self.member,
                                            proposed_by=self.staff, status="active", started=timezone.now())
        self.api(self.c, "block", {"kind": "mentorship", "id": match.pk}, 404)
        self.api(self.a, "block", {"kind": "mentorship", "id": match.pk})
        match.refresh_from_db()
        self.assertEqual((match.status, match.end_reason), ("ended", ""))
        self.assertFalse(m.Notice.objects.filter(workspace=self.mentor, body__icontains="block").exists())
        asked.status = "waiting"
        asked.save()
        with self.assertRaisesMessage(s.Refused, "can't be matched"):
            s.propose(self.staff, asked, self.mentor)

    def test_account_deletion_request(self):
        self.api(self.a, "account/delete", {"confirm": "no"}, 422)
        self.api(self.a, "me")
        self.api(self.a, "account/delete", {"confirm": "yes", "reason": "Moving on"})
        self.assertFalse(DeviceSession.objects.filter(user=self.member.identity.user).exists())
        self.api(self.a, "me", status=401)
        self.api(self.b, "me")
        mail = m.SharedMail.objects.get()
        self.assertIn("delete my account", mail.subject)
        self.assertIn("Moving on", mail.body)
        again = self.login(self.member.identity.email)
        self.api(again, "account/delete", {"confirm": "yes"})
        self.assertEqual(m.SharedMail.objects.count(), 1)

    def test_public_privacy_and_deletion_pages(self):
        for path, words in (("/privacy/", "Privacy policy"), ("/delete-account/", "Delete your DigiNorth account")):
            page = Client().get(path)
            self.assertContains(page, words)
            self.assertContains(page, "admin@diginorth.net")

    def test_push_check_delivers_nothing_and_hides_key_details(self):
        import os
        import sys
        from io import StringIO
        from unittest.mock import MagicMock
        from django.core.management import call_command
        from django.core.management.base import CommandError

        firebase = MagicMock()
        firebase.get_app.return_value.project_id = "test-project"
        send = firebase.messaging.send
        self.api(self.a, "device", {"token": "fictional-test-token"})
        modules = {"firebase_admin": firebase, "firebase_admin.messaging": firebase.messaging}
        with patch.dict(sys.modules, modules), patch.dict(os.environ, {"GOOGLE_APPLICATION_CREDENTIALS": __file__}):
            out = StringIO()
            call_command("mobile_push", check=True, stdout=out)
            self.assertIn("test-project. Nothing was delivered. Android phones with notifications on: 1.", out.getvalue())
            self.assertEqual(send.call_count, 1)
            self.assertIs(send.call_args.kwargs["dry_run"], True)
            send.side_effect = RuntimeError("private detail")
            with self.assertRaises(CommandError) as failed:
                call_command("mobile_push", check=True, stdout=out)
            self.assertNotIn("private", str(failed.exception))
            os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = __file__ + ".missing"
            with self.assertRaisesMessage(CommandError, "cannot be read"):
                call_command("mobile_push", check=True, stdout=out)

    def test_apple_key_is_checked_and_its_token_reused(self):
        import os
        import sys
        import tempfile
        from pathlib import Path
        from types import SimpleNamespace
        from unittest.mock import MagicMock
        from django.core.management.base import CommandError
        from config.mobile.management.commands import mobile_push as push

        def answer(status, reason=""):
            return SimpleNamespace(status_code=status, json=lambda: {"reason": reason}, raise_for_status=lambda: None)

        with patch.dict(os.environ, {name: "" for name in push.APPLE}):
            self.assertIn("iPhone is not set up", push.apple_check())
        with tempfile.TemporaryDirectory() as folder:
            key = Path(folder) / "key.p8"
            key.write_text("fictional")
            signer, web = MagicMock(), MagicMock()
            signer.encode.side_effect = ["first", "second"]
            post = web.Client.return_value.__enter__.return_value.post
            settings = {"APNS_TEAM_ID": "TEAM", "APNS_KEY_ID": "KEY", "APNS_KEY_FILE": str(key),
                        "APNS_TOPIC": "net.example", "APNS_SANDBOX": "0"}
            with patch.dict(sys.modules, {"jwt": signer, "httpx": web}), patch.dict(os.environ, settings):
                post.return_value = answer(400, "BadDeviceToken")
                self.assertIn("Apple accepted the key (live service)", push.apple_check())
                self.assertTrue(post.call_args.args[0].startswith("https://api.push.apple.com/"))
                post.return_value = answer(403, "InvalidProviderToken")
                with self.assertRaisesMessage(CommandError, "403 InvalidProviderToken"):
                    push.apple_check()
                post.return_value = answer(410, "Unregistered")
                with self.assertRaises(push.Gone):
                    push.send(SimpleNamespace(platform="ios", push_token="x"), SimpleNamespace(pk=1))
                self.assertEqual(signer.encode.call_count, 1)
                with patch.object(push.time, "time", return_value=time.time() + push.APPLE_TOKEN_AGE + 5):
                    self.assertEqual(push.apple_token(), "second")

    def test_one_failing_phone_does_not_stop_the_others(self):
        from django.core.management.base import CommandError
        from config.mobile.management.commands import mobile_push
        from config.mobile.models import PushReceipt

        for n, c in enumerate((self.a, self.b, self.c)):
            self.api(c, "device", {"token": f"fictional-{n}"})
        for w in (self.member, self.mentor, self.lead):
            m.Notice.objects.create(workspace=w, event_key="engage:test", kind="community", target=1,
                                    module="community", title="New reply")

        def send(session, notice):
            if session.push_token == "fictional-0":
                raise mobile_push.Gone
            if session.push_token == "fictional-1":
                raise TimeoutError

        with (patch.object(mobile_push, "quiet", return_value=False), patch.object(mobile_push, "send", side_effect=send) as sent):
            with self.assertRaisesMessage(CommandError, "TimeoutError"):
                mobile_push.deliver(timezone.now())
            self.assertEqual(sent.call_count, 3)
            self.assertEqual(mobile_push.deliver(timezone.now()), 0)
        self.assertEqual(PushReceipt.objects.exclude(sent=None).count(), 1)
        # The removed app is forgotten. The one that timed out is kept.
        self.assertFalse(DeviceSession.objects.filter(push_token="fictional-0").exists())
        self.assertTrue(DeviceSession.objects.filter(push_token="fictional-1", push_enabled=True).exists())

    def test_app_activity_reaches_the_website_reports(self):
        from config.engage import jobs, questions
        from config.engage.models import Visit

        user = self.member.identity.user
        user.refresh_from_db()
        self.assertTrue(user.last_login)
        type(user).objects.filter(pk=user.pk).update(last_login=None)
        self.member = type(self.member).objects.get(pk=self.member.pk)
        self.assertFalse(questions.active_recently(self.member))
        m.Notice.objects.create(workspace=self.member, event_key="engage:test", kind="community", target=1,
                                module="community", title="New reply")
        first = self.api(self.a, "activity", {"page": "community", "device": "phone"})
        self.assertEqual(first["unread"], 1)
        row = Visit.objects.get(pk=first["id"])
        self.assertEqual((row.workspace, row.page, row.path, row.device), (self.member, "community-feed", "/app/community", "phone"))
        self.assertTrue(questions.active_recently(self.member))
        self.assertEqual(jobs.last_seen(self.member), row.started)

        # Time is capped by the clock, never shrinks, and belongs to the person who opened the screen.
        Visit.objects.filter(pk=row.pk).update(started=timezone.now() - timedelta(seconds=60))
        self.api(self.b, f"activity/{row.pk}", {"seconds": 50})
        self.assertEqual(Visit.objects.get(pk=row.pk).seconds, 0)
        self.api(self.a, f"activity/{row.pk}", {"seconds": 9999})
        kept = Visit.objects.get(pk=row.pk).seconds
        self.assertTrue(60 <= kept <= 67)
        self.api(self.a, f"activity/{row.pk}", {"seconds": 5})
        self.assertEqual(Visit.objects.get(pk=row.pk).seconds, kept)
        self.assertIsNone(self.api(self.a, "activity", {"page": "../admin"})["id"])
        self.api(Client(), "activity", {"page": "home"}, 401)

    def test_app_problems_are_counted_without_private_text(self):
        from config.behaviour.models import Event
        from config.mobile import activity

        with self.assertLogs("config.mobile.activity", "ERROR"):
            for _ in range(activity.PROBLEMS_PER_HOUR + 3):
                self.api(self.a, "problem", {"page": "thread", "version": "0.4.0",
                         "message": 'Cannot read "my secret" for lee@example.org at 08012345678'})
        rows = Event.objects.filter(kind=activity.PROBLEM)
        self.assertEqual(rows.count(), activity.PROBLEMS_PER_HOUR)
        self.assertEqual(rows[0].detail, "thread · android 0.4.0 · Cannot read [text] for [removed] at [number]")
        self.api(self.a, "activity", {"page": "home"})
        found = activity.summary(timezone.now() - timedelta(days=1), [self.member.pk, self.mentor.pk])
        self.assertEqual((found["members"], found["count"], len(found["problems"])), (1, activity.PROBLEMS_PER_HOUR, 8))

    def test_profile_rsvp_ideas_and_preferences(self):
        data = self.api(self.a, "profile")
        self.assertTrue(data["fields"])
        self.api(
            self.a,
            "profile",
            {"first_name": "Lee", "last_name": "Lab", "location": "Kano"},
        )
        self.assertEqual(self.api(self.a, "me")["name"], "Lee Lab")
        self.api(
            self.a,
            "ideas",
            {"title": "New idea", "problem": "Delay", "solution": "Try"},
        )
        self.assertFalse(self.api(self.b, "ideas")["items"])
        event = m.Meeting.objects.create(
            scope=self.scope,
            created_by=self.staff,
            title="Test",
            purpose="Practice",
            audience="scope",
            starts=timezone.now() + timedelta(days=2),
            ends=timezone.now() + timedelta(days=2, hours=1),
        )
        m.Meeting.objects.filter(pk=event.pk).update(flyer=f"flyers/{'a' * 32}.webp", online_url="https://meet.example.test/a")
        row = self.api(self.a, "events")["items"][0]
        self.assertEqual((row["about"], row["online"]), ("Practice", "https://meet.example.test/a"))
        self.assertEqual([row[key].rsplit("/", 1)[1] for key in ("flyer", "flyer_small")], ["full.webp", "small.webp"])
        for answer in ("yes", "yes", "no"):
            self.api(self.a, f"events/{event.pk}", {"attend": answer})
        self.assertFalse(event.registrations.get().confirmed)

    def test_one_time_link_expiry_and_account_boundary(self):
        from config.accounts import recovery

        for expired in (True, False):
            key = uuid4().hex
            link = recovery.SignInLink.objects.create(
                user=self.member.identity.user,
                digest=recovery.digest(key),
                expires=timezone.now() + timedelta(minutes=-5 if expired else 5),
            )
            d = {
                "platform": "ios",
                "token": key,
                "email": self.member.identity.email,
                "confirm": "yes",
            }
            c = Client()
            self.api(c, "link", status=404)
            self.api(c, "link", {**d, "email": self.mentor.identity.email}, 422)
            self.api(self.b, "link", d, 409)
            self.api(c, "link", {**d, "confirm": "no"}, 409)
            link.refresh_from_db()
            self.assertIsNone(link.used)
            result = self.api(c, "link", d, 422 if expired else 200)
            if not expired:
                self.assertTrue(result["token"])
                self.api(c, "link", d, 422)

    def test_activation_without_browser_session(self):
        data = {
            "full_name": "New Person",
            "email": "new@example.test",
            "phone": "+234 800 1234567",
            "institution": "KASU",
            "field": "Engineering",
            "current_status": "__write_in__",
            "current_status_other": "Researcher",
            "consent": "on",
        }
        c = Client()
        with (
            patch(
                "config.people.intake.deliver_email", return_value={"id": "stub"}
            ) as mail,
            self.captureOnCommitCallbacks(execute=True),
        ):
            self.api(c, "registration", data)
        key = (
            urlsplit(mail.call_args.args[3].split()[-1]).path.strip("/").split("/")[-1]
        )
        d = {
            "email": data["email"],
            "platform": "android",
            "token": key,
            "confirm": "yes",
            "password1": "Local-test-Ok-72963",
            "password2": "Local-test-Ok-72963",
        }
        self.api(c, "activate", {**d, "email": "other@example.test"}, 422)
        self.api(c, "activate", {**d, "password2": "wrong"}, 422)
        self.assertIsNone(ApplicantIntake.objects.get().identity_id)
        token = self.api(c, "activate", d)["token"]
        self.api(c, "activate", d, 422)
        self.api(c, "me", status=401)
        c.defaults["HTTP_AUTHORIZATION"] = "Bearer " + token
        self.assertTrue(self.api(c, "me")["applicant"])

    def test_team_question_and_receipt_scope(self):
        stage = m.ProjectStage.objects.create(
            scope=self.scope, name="First", position=100
        )
        project = m.Project.objects.create(
            scope=self.scope,
            created_by=self.staff,
            lead=self.lead,
            title="Lab",
            stage=stage,
        )
        q = e.Question.objects.create(
            project=project,
            owner=self.lead,
            created_by=self.lead,
            prompt="What would help?",
            status="open",
        )
        path = f"projects/{project.pk}/answer"
        with (
            patch("config.engage.jobs.is_on", return_value=True),
            patch("config.engage.questions.is_on", return_value=True),
        ):
            self.assertEqual(
                self.api(self.a, "projects")["items"][0]["question"]["id"], q.pk
            )
            self.api(self.a, path, {"question": q.pk, "text": "A shared timetable"})
            self.assertEqual(q.answers.get().member, self.member)
            self.assertFalse(project.roster.exists())
            self.assertNotIn("A shared timetable", str(self.api(self.b, "projects")))
            q.status = "closed"
            q.save()
            self.api(self.a, path, {"question": q.pk, "text": "late"}, 409)
            self.api(self.a, "ideas/arbitrary-data", {"title": "x"}, 404)

    def test_account_links_are_redacted_in_request_logs(self):
        import logging
        from config.invitation_url import RedactInvitationURL
        for path in ("login/link", "join/account", "invitations/accept", "login/reset/user"):
            record = logging.LogRecord("django.request", logging.WARNING, "", 0,
                                       "Bad request %s", (f"/{path}/private-token/?query=private",), None)
            self.assertTrue(RedactInvitationURL().filter(record))
            self.assertNotIn("private", record.getMessage())
            self.assertIn("[redacted]", record.getMessage())

    def test_release_link_associations(self):
        import os

        c = Client()
        android = "/.well-known/assetlinks.json"
        apple = "/.well-known/apple-app-site-association"
        with patch.dict(os.environ, ANDROID_RELEASE_SHA256="", APPLE_APP_PREFIX=""):
            self.assertEqual(c.get(android).status_code, 404)
            self.assertEqual(c.get(apple).status_code, 404)
        with patch.dict(
            os.environ,
            ANDROID_RELEASE_SHA256=":".join(["AB"] * 32),
            APPLE_APP_PREFIX="TEST123456",
            DIGINORTH_LINK_VARIANT="production",
        ):
            self.assertEqual(
                c.get(android).json()[0]["target"]["package_name"],
                "net.diginorth.mobile",
            )
            self.assertEqual(
                c.get(apple).json()["applinks"]["details"][0]["appID"],
                "TEST123456.net.diginorth.mobile",
            )

            with patch.dict(os.environ, DIGINORTH_LINK_VARIANT="preview"):
                with self.settings(PUBLIC_BASE_URL="https://testserver"):
                    self.assertEqual(c.get(android).json()[0]["target"]["package_name"], "net.diginorth.mobile.expopreview")
                    self.assertEqual(c.get(apple).json()["applinks"]["details"][0]["appID"], "TEST123456.net.diginorth.mobile.expopreview")
                with self.settings(PUBLIC_BASE_URL="https://diginorth.net", ALLOWED_HOSTS=["diginorth.net"]):
                    self.assertEqual(c.get(android, HTTP_HOST="diginorth.net").status_code, 404)
                    self.assertEqual(c.get(apple, HTTP_HOST="diginorth.net").status_code, 404)

    def test_failed_login_counts_survive_domain_rollback(self):
        with patch("config.accounts.throttle.EMAIL_PER_IP_LIMIT", 1):
            c = Client()
            body = {
                "platform": "ios",
                "email": "missing@example.test",
                "password": "test",
            }
            self.api(c, "login", body, 401)
            self.api(c, "login", body, 429)
