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
