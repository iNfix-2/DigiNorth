from django.core.management.base import BaseCommand

from config.operations.mail_delivery import process


class Command(BaseCommand):
    help = "Send shared mailbox emails that are due: scheduled messages, retries, and anything a restart interrupted."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=500)
        parser.add_argument("--seconds", type=int, default=50)

    def handle(self, *args, **options):
        from config.operations.campaigns import prepare_reminders
        prepare_reminders()
        sent = process(limit=max(1, min(options["limit"], 2000)), seconds=max(5, options["seconds"]))
        if sent:
            self.stdout.write(f"Sent {sent} shared mailbox email{'' if sent == 1 else 's'}.")
