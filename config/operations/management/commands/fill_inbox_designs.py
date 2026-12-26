"""Give mail that reached DigiNorth Mail before designs were kept its sender's design, fetched again from the mail service.

Only incoming mail without a design is touched, and only its design: words, folder, read state and conversation stay as they are.
Safe to run again: a message that has its design is skipped.
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from config.operations.models import SharedMail
from config.operations.shared_mail import fetch_received, incoming_design


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Count what would get a design, and keep nothing.")

    def handle(self, *args, **options):
        waiting = SharedMail.objects.filter(author__isnull=True, html="").exclude(folder__in=("drafts", "outbox", "scheduled")).defer("attachment")
        filled = plain = failed = 0
        for mail in waiting.order_by("pk"):
            try:
                design = incoming_design(fetch_received(mail.key))
            except Exception as error:  # noqa: BLE001 - one message the mail service no longer has must not stop the rest
                failed += 1
                self.stdout.write(f"  #{mail.pk} could not be fetched: {type(error).__name__}")
                continue
            if not design:
                plain += 1
                continue
            if not options["dry_run"]:
                with transaction.atomic():
                    row = SharedMail.objects.select_for_update().defer("attachment").get(pk=mail.pk)
                    if row.html or row.author_id:
                        continue
                    SharedMail.objects.filter(pk=row.pk).update(html=design["html"], compose={**(row.compose or {}), "incoming": True})
            filled += 1
            self.stdout.write(f"  #{mail.pk} {mail.subject[:70]}")
        self.stdout.write(f"{'Would give' if options['dry_run'] else 'Gave'} {filled} message{'s' if filled != 1 else ''} their design. "
                          f"Plain words only: {plain}. Could not fetch: {failed}.")
