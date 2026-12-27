from django.core.management.base import BaseCommand

from config.people.models import PortalEvent
from config.people.portal import send_event
from config.people.models import ApplicantIntake
from config.people.intake import send_invite


class Command(BaseCommand):
    help = "Retry pending public application emails."

    def handle(self, *args, **options):
        for pk in ApplicantIntake.objects.filter(provider_id="").values_list("pk", flat=True).iterator():
            send_invite(pk)
        for pk in PortalEvent.objects.filter(email_pending=True).values_list("pk", flat=True).iterator():
            send_event(pk)
