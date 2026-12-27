from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from uuid import uuid4

from config.people.invitations import deliver_email, sanitise_mail_error


class Command(BaseCommand):
    help = "Send an explicit test email through the configured Resend API."

    def add_arguments(self, parser):
        parser.add_argument("--to", required=True, help="Authorised recipient email address")

    def handle(self, *args, **options):
        if not settings.RESEND_API_KEY or not settings.RESEND_DOMAIN or not settings.RESEND_FROM_EMAIL:
            raise CommandError("Configure RESEND_API_KEY, RESEND_DOMAIN and RESEND_FROM_EMAIL in the private .env file.")
        try:
            result = deliver_email(
                options["to"], "DigiNorth Resend configuration test",
                "<div style='font-family:Arial;color:#0F172A'><h2 style='color:#2563EB'>DigiNorth</h2><p>Resend accepted this test email request.</p><p>DigiNorth Management</p></div>",
                "DigiNorth\nResend accepted this test email request.\nDigiNorth Management",
                idempotency_key="diginorth-test-" + uuid4().hex,
            )
        except Exception as error:
            raise CommandError(f"Resend request failed: {sanitise_mail_error(error)}") from None
        email_id = getattr(result, "id", "") or (result.get("id", "") if isinstance(result, dict) else "")
        if not email_id:
            raise CommandError("Resend returned no email reference.")
        self.stdout.write(self.style.SUCCESS(f"Resend accepted the request. Email ID: {email_id}"))
