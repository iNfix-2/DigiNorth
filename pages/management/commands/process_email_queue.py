from django.core.management.base import BaseCommand

from pages.services.email import EmailService


class Command(BaseCommand):
    help = "Send a controlled batch of queued DigiNorth email messages. Run this from a worker/scheduler, never a web request."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=100)

    def handle(self, *args, **options):
        self.stdout.write(self.style.SUCCESS(f"Processed {EmailService.process_queue(max(1, options['limit']))} email messages."))
