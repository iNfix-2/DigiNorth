"""Classroom regression tests never contact a media server or real learners."""
from datetime import timedelta
from unittest import skipIf
from unittest.mock import AsyncMock, patch

from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from config.accounts.models import Role, Scope
from config.operations.models import Task
from config.people.models import Capability, Membership, WorkspaceGrant
from config.streaming import classroom
from config.streaming.models import Lesson, Answer, Seat
from config.streaming.views import api
from config.test_people import workspace


@skipIf(api is None, "the livekit-api library is not installed")
@override_settings(LIVE_ENABLED=True, LIVE_CLASSROOM=True, LIVE_STUDENT_AUDIO=True, LIVE_SLIDES=True,
                   LIVEKIT_URL="wss://example.invalid", LIVEKIT_API_KEY="test", LIVEKIT_API_SECRET="x" * 40,
                   PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class ClassroomTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.teacher = workspace("instructor", Role.MANAGEMENT)
        cls.peer = workspace("another", Role.MANAGEMENT)
        cls.member = workspace("student", Role.MEMBER)
        cls.other = workspace("second", Role.MEMBER)
        cls.outside = workspace("outside", Role.MEMBER, Scope.ECOSYSTEM)
        for ws in (cls.member, cls.other, cls.outside):
            Membership.objects.get_or_create(identity=ws.identity, scope=ws.scope)
        cls.room = f"dn-academy-{cls.teacher.pk}-example"
        classroom.start(cls.teacher, cls.room, "Conditions")
        classroom.admit(cls.member, cls.room, "guest", "Learner")
        classroom.admit(cls.other, cls.room, "guest2", "Another")

    def setUp(self):
        self.host = Client()
        self.host.force_login(self.teacher.identity.user)
        self.client.force_login(self.member.identity.user)
        self.url = reverse("live-classroom")
        self.guest("state")

    def guest(self, action, **data):
        return self.client.post(self.url, {"room": self.room, "action": action, "seat": "guest", **data},
                                content_type="application/json")

    def teach(self, action, **data):
        return self.host.post(self.url, {"room": self.room, "host": True, "action": action, **data},
                              content_type="application/json")

    def test_scoped_roles_and_templates(self):
        self.assertContains(self.host.get(reverse("live-studio")), 'id="classToggle"')
        watch = self.client.get(reverse("live-watch"))
        self.assertContains(watch, 'id="guestPad"')
        self.assertEqual(watch["Permissions-Policy"], "camera=(), microphone=(self), display-capture=()")
        self.assertEqual(self.guest("history", host=True).status_code, 403)
        self.assertEqual(self.guest("launch").status_code, 403)
        self.assertEqual(self.guest("state", seat="guest2").status_code, 404)
        self.host.force_login(self.peer.identity.user)
        self.assertEqual(self.teach("state").status_code, 403)
        self.client.force_login(self.outside.identity.user)
        self.assertEqual(self.guest("state").status_code, 404)
        self.client.force_login(self.member.identity.user)
        Membership.objects.filter(identity=self.member.identity).update(status="inactive")
        self.assertEqual(self.guest("raise").status_code, 403)

    @override_settings(LIVE_CLASSROOM=False, LIVE_STUDENT_AUDIO=False)
    def test_disabled(self):
        self.assertEqual(self.guest("state").status_code, 404)
        self.assertNotContains(self.host.get(reverse("live-studio")), 'id="classToggle"')

    def test_hand_and_board_turn(self):
        self.assertTrue(self.guest("raise").json()["raised"])
        self.assertIn("raised", self.teach("state").json()["people"][0])
        self.assertEqual(self.guest("stroke").status_code, 403)
        self.teach("inviteBoard", target="guest")
        turn = self.guest("acceptBoard").json()["turn"]
        self.assertTrue(turn)
        self.assertEqual(self.guest("stroke", turn=turn, points=[[0, 2], [9999, 0]]).status_code, 422)
        ink = [[5, 6], [10, 14]]
        self.assertEqual(self.guest("stroke", turn=turn, points=ink).status_code, 200)
        self.assertEqual(self.teach("state").json()["ink"], [ink])
        self.guest("undo", turn=turn)
        self.assertEqual(self.teach("state").json()["ink"], [])
        self.teach("stopBoard")
        self.assertEqual(self.guest("stroke", turn=turn, points=ink).status_code, 403)

    def test_finished_turn_freezes_guest_ink_and_stale_offers_expire(self):
        self.teach("inviteBoard", target="guest")
        Seat.objects.filter(identity="guest").update(invited=timezone.now()-timedelta(minutes=2))
        self.assertEqual(self.guest("acceptBoard").status_code, 422)
        self.assertFalse(self.guest("state").json()["boardOffer"])
        self.teach("inviteBoard", target="guest")
        turn = self.guest("acceptBoard").json()["turn"]
        points = [[2, 4], [5, 15]]
        self.guest("stroke", turn=turn, points=points)
        self.assertFalse(self.guest("finishBoard", turn=turn).json()["turn"])
        self.assertEqual(self.guest("undo", turn=turn).status_code, 403)
        self.assertEqual(self.teach("state").json()["ink"], [points])
        self.assertEqual(self.teach("stopBoard").json()["ink"], [])

    @patch("config.streaming.classroom.api.LiveKitAPI")
    def test_mic_requires_invite_consent_and_revoke(self, service):
        rpc = AsyncMock()
        service.return_value.__aenter__.return_value.room = rpc
        self.assertEqual(self.guest("acceptMic").status_code, 422)
        self.teach("inviteMic", target="guest")
        rpc.update_participant.assert_not_awaited()
        with self.captureOnCommitCallbacks(execute=True):
            self.assertTrue(self.guest("acceptMic").json()["speaking"])
        msg = rpc.update_participant.await_args.args[0]
        self.assertEqual(msg.identity, "guest")
        self.assertTrue(msg.permission.can_publish)
        self.assertFalse(msg.permission.can_publish_data)
        self.assertEqual(list(msg.permission.can_publish_sources), [api.TrackSource.MICROPHONE])
        self.teach("mute")
        self.assertFalse(rpc.update_participant.await_args.args[0].permission.can_publish)
        self.assertFalse(self.guest("state").json()["speaking"])

    @patch("config.streaming.classroom.microphone", new_callable=AsyncMock)
    def test_stale_audio_reconciliation(self, rpc):
        lesson = Lesson.objects.get(room=self.room)
        lesson.speaker, lesson.until = "guest", timezone.now() - timedelta(seconds=1)
        lesson.save()
        classroom.sweep(lesson.pk)
        rpc.assert_awaited_once_with(self.room, "guest", False)
        lesson.refresh_from_db()
        self.assertFalse(lesson.speaker)

    def test_no_early_answers_and_no_duplicate_votes(self):
        item = self.teach("launch", kind="quiz", question="50 >= 50?", options=["Yes","No"],
                          correct=0, seconds=45).json()["activity"]
        state = self.guest("state").json()
        for key in ("correct", "totals", "solutions"):
            self.assertNotIn(key, state["activity"])
        self.assertNotIn("people", state)
        for _ in range(2):
            self.guest("answer", id=item["id"], value="0")
        self.assertEqual(Answer.objects.count(), 1)
        self.assertEqual(self.guest("answer", id=item["id"], value="1").status_code, 422)
        self.teach("close", id=item["id"])
        self.assertNotIn("correct", self.guest("state").json()["activity"])
        self.teach("share", id=item["id"])
        self.assertEqual(self.guest("state").json()["activity"]["totals"], [1,0])
        self.assertEqual(self.guest("answer", id=item["id"], value="0").status_code, 422)

    def test_expired_poll_and_private_solutions(self):
        poll = self.teach("launch", kind="poll", question="Again?", options=["Yes","No"],
                          seconds=60).json()["activity"]
        Lesson.objects.get(room=self.room).activities.update(deadline=timezone.now()-timedelta(seconds=1))
        self.assertEqual(self.guest("answer", id=poll["id"], value="0").status_code, 422)
        item = self.teach("launch", kind="code", question="Write a condition", seconds=60).json()["activity"]
        self.guest("answer", id=item["id"], value="<script>private</script>")
        self.teach("share", id=item["id"])
        self.assertNotIn("solutions", self.guest("state").json()["activity"])
        self.assertIn("solutions", self.teach("state").json()["activity"])
        classroom.finish(self.teacher, self.room)
        self.assertNotIn("<script>", self.teach("review").json()["summary"])

    def test_assignment_approval_scope_and_retry(self):
        classroom.finish(self.teacher, self.room)
        self.assertEqual(self.guest("state").status_code, 404)
        self.assertFalse(self.teach("review").json()["canAssign"])
        args = dict(summary="A condition compares two values.", exercise="Test 49, 50 and 51.",
                    due="2090-01-05T16:00", recipients=[self.member.pk], confirmed=True)
        self.assertEqual(self.teach("assign", **args).status_code, 403)
        WorkspaceGrant.objects.get_or_create(workspace=self.teacher, capability=Capability.WORK)
        self.assertEqual(self.teach("save", **args).status_code, 200)
        self.assertFalse(Task.objects.exists())
        self.assertEqual(self.teach("assign", **{**args, "confirmed":False}).status_code, 422)
        self.assertEqual(self.teach("assign", **{**args, "recipients":[self.other.pk]}).status_code, 422)
        with patch("config.operations.services.inform") as notify:
            for _ in range(2):
                self.assertEqual(self.teach("assign", **args).status_code, 200)
            notify.assert_called_once()
        task = Task.objects.get()
        self.assertEqual(task.assignee, self.member)
        self.assertEqual(task.due.hour, 15)

    @patch("config.streaming.views.api.LiveKitAPI")
    def test_room_needs_real_owner_and_scoped_member(self, service):
        rpc = AsyncMock()
        service.return_value.__aenter__.return_value.room = rpc
        url = reverse("live-access")
        rpc.list_rooms.return_value = api.ListRoomsResponse(rooms=[
            api.Room(name=self.room, metadata="Conditions", num_publishers=1)])
        rpc.list_participants.return_value = api.ListParticipantsResponse(participants=[
            api.ParticipantInfo(identity="guest", is_publisher=True)])
        self.assertEqual(self.client.post(url, {"action":"list"}).json()["sessions"], [])
        rpc.list_participants.return_value = api.ListParticipantsResponse(participants=[
            api.ParticipantInfo(identity=f"teacher-{self.teacher.pk}", is_publisher=True)])
        ticket = self.client.post(url, {"action":"join", "room":self.room}).json()
        self.assertTrue(Seat.objects.filter(member=self.member, identity=ticket["seat"]).exists())
        grant = api.TokenVerifier("test", "x" * 40).verify(ticket["token"]).video
        self.assertFalse(grant.can_publish or grant.can_publish_data)
        session = self.host.post(url, {"action":"start", "title":"Test"}).json()
        self.assertTrue(Lesson.objects.filter(room=session["room"], owner=self.teacher).exists())
        self.host.post(url, {"action":"end", "room":session["room"]})
        self.assertIsNotNone(Lesson.objects.get(room=session["room"]).ended)
