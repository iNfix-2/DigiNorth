from uuid import uuid4

from django.test import TestCase

from config.operations.models import SharedMail
from config.people.followup_queue import correspondence


class FollowupReplyTests(TestCase):
    def test_only_thread_and_original_recipient_match_counts_as_reply(self):
        first, second = "first@example.test", "second@example.test"
        key = uuid4()
        SharedMail.objects.create(key=key, folder="archive", original_folder="sent",
                                  address=first, recipients=[first])
        reply = SharedMail.objects.create(key=uuid4(), folder="f1", thread=key, address=first)
        unrelated = SharedMail.objects.create(key=uuid4(), folder="inbox", address=first)
        different_sender = SharedMail.objects.create(key=uuid4(), folder="inbox", thread=key, address=second)
        result = correspondence({first, second})
        self.assertEqual(result[first], [(unrelated, False), (reply, True)])
        self.assertEqual(result[second], [(different_sender, False)])


from django.contrib.auth import get_user_model
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from config.accounts.models import EmailIdentity, Role, RoleAssignment, Scope
from config.people import models as pm
from config.people.followup_queue import topic, waiting_messages
from config.people.forms import RequirementConfigForm


class ReplyWithoutThreadTests(TestCase):
    def test_a_re_reply_to_what_we_sent_counts_even_without_the_thread(self):
        address = "akojuru@example.test"
        SharedMail.objects.create(key=uuid4(), folder="sent", address=address, recipients=[address], subject="Please confirm your DigiMail connection")
        reply = SharedMail.objects.create(key=uuid4(), folder="inbox", address=address, subject="Re: Please confirm your DigiMail connection")
        again = SharedMail.objects.create(key=uuid4(), folder="inbox", address=address, subject="RE: Re:  please confirm your DigiMail connection")
        cold = SharedMail.objects.create(key=uuid4(), folder="inbox", address=address, subject="Re: Something we never sent")
        same_words = SharedMail.objects.create(key=uuid4(), folder="inbox", address=address, subject="Please confirm your DigiMail connection")
        result = dict((mail.pk, matched) for mail, matched in correspondence({address})[address])
        self.assertEqual((result[reply.pk], result[again.pk], result[cold.pk], result[same_words.pk]), (True, True, False, False))
        self.assertEqual(topic("Fwd: RE: Hello  there"), "hello there")


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class WaitingForAnAnswerTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        user = get_user_model().objects.create_user(username="ada", password="x", first_name="Ada")
        cls.ada = EmailIdentity.objects.create(user=user, email="ada@example.test")
        boss = get_user_model().objects.create_user(username="boss", password="x", first_name="Casey")
        cls.manager = RoleAssignment.objects.create(identity=EmailIdentity.objects.create(user=boss, email="boss@example.test"),
                                                    role=Role.MANAGEMENT, scope=Scope.ECOSYSTEM, is_default=True)
        pm.WorkspaceGrant.objects.create(workspace=cls.manager, capability=pm.Capability.REVIEW)
        member = RoleAssignment.objects.create(identity=cls.ada, role=Role.MEMBER, scope=Scope.ECOSYSTEM, is_default=True)
        pm.Membership.objects.update_or_create(identity=cls.ada, scope=Scope.ECOSYSTEM, defaults={"status": "active"})
        cls.member = member

    def test_member_messages_wait_on_home_until_answered_or_archived(self):
        question = SharedMail.objects.create(key=uuid4(), folder="inbox", address="ada@example.test", subject="Re: Week 1 task")
        SharedMail.objects.create(key=uuid4(), folder="inbox", address="stranger@example.test", subject="Buy now")
        self.assertEqual(waiting_messages(), [question])
        self.client.force_login(self.manager.identity.user)
        home = self.client.get(reverse("dashboard")).content.decode()
        self.assertIn("1 message from a member is waiting", home)
        self.assertIn("Active members", home)
        self.assertIn("Accepted invitations", home)
        self.assertNotIn("Total members", home)
        page = self.client.get(reverse("admin-followups"), {"show": "waiting"})
        self.assertContains(page, "Waiting for an answer")
        # Answered: an email to Ada after her message.
        answer = SharedMail.objects.create(key=uuid4(), folder="sent", address="ada@example.test", recipients=["ada@example.test"], subject="Re: Week 1 task")
        self.assertEqual(waiting_messages(), [])
        answer.delete()
        # Archived without an answer also clears it.
        SharedMail.objects.filter(pk=question.pk).update(folder="archive")
        self.assertEqual(waiting_messages(), [])

    def test_orientation_text_needs_someone_to_confirm_it(self):
        step = pm.Requirement.objects.get(scope=Scope.ECOSYSTEM, source=pm.Requirement.Source.ORIENTATION)
        base = {"title": step.title, "description": step.description or "Orientation", "position": step.position, "required": True}
        form = RequirementConfigForm({**base, "method": "", "material": "Read this before the first meeting."}, instance=step)
        self.assertFalse(form.is_valid())
        self.assertIn("Not open yet", str(form.errors["method"]))
        form = RequirementConfigForm({**base, "method": "member", "material": "Read this before the first meeting."}, instance=step)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertTrue(RequirementConfigForm({**base, "method": "", "material": ""}, instance=step).is_valid())
