from django.core.management.base import BaseCommand
from config.people.intake import queue_intake
from config.people.models import ApplicantIntake, PortalApplication


class Command(BaseCommand):
    help = "Invite previously submitted community applicants once."

    def handle(self, *args, **options):
        for app in PortalApplication.objects.exclude(status="Declined").iterator():
            queue_intake(app.email,app.full_name,app)
        rows = ApplicantIntake.objects.filter(application__isnull=False)
        self.stdout.write(f"Submitted applicants: {rows.count()}; provider accepted: {rows.exclude(provider_id='').count()}; pending: {rows.filter(provider_id='').count()}")
