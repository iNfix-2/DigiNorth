from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from config.streaming.classroom import MEDIA_ERRORS, sweep
from config.streaming.models import Lesson


class Command(BaseCommand):
    help = "Revoke expired guest audio, close abandoned lessons and purge old classroom material."

    def add_arguments(self, parser):
        parser.add_argument("--purge-after-days", type=int, default=0)

    def handle(self, *args, **options):
        failures = 0
        for pk in Lesson.objects.filter(ended=None).values_list("pk", flat=True):
            try:
                sweep(pk)
            except MEDIA_ERRORS:
                failures += 1
        days = options["purge_after_days"]
        if days > 0:
            # The original tasks, submission records and notices remain in Operations.
            Lesson.objects.filter(ended__lt=timezone.now() - timedelta(days=days)).delete()
        if failures:
            raise CommandError(f"Retry classroom reconciliation for {failures} lesson(s).")
