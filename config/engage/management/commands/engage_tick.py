from django.core.management.base import BaseCommand

from config.engage import delivery, jobs


class Command(BaseCommand):
    help = "Write due reminders, weekly summaries and away emails (each only if switched on), then send what is waiting."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="List what would be sent; write and send nothing.")

    def handle(self, *args, **options):
        if options["dry_run"]:
            delivery.send_pending(dry_run=True, write=self.stdout.write)
            return
        jobs.tick(write=self.stdout.write)
