"""File the emails DigiNorth already sent by itself in the Sent folder of DigiNorth Mail. Safe to run again: each email is filed once."""
from datetime import datetime, timezone as tz
from urllib.parse import urljoin

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from django.template.loader import render_to_string
from django.utils.html import format_html

from config.engage.emails import notice_html
from config.engage.models import Email
from config.engage.sent import keep
from config.operations.models import NotificationEmail
from config.people.models import ApplicantIntake, PortalEvent, RegistrationApproval

# Notification emails sent before this moment had the older plain look; their copies are rebuilt in that look.
BRANDED_SINCE = datetime(2026, 12, 21, 20, 38, tzinfo=tz.utc)
DONE = {"accepted": "sent", "delivered": "delivered", "bounced": "bounced", "complained": "bounced", "suppressed": "bounced", "failed": "failed"}


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Count what would be filed, and keep nothing.")

    def handle(self, *args, **options):
        with transaction.atomic():
            self.fill()
            if options["dry_run"]:
                transaction.set_rollback(True)
                self.stdout.write("Dry run: nothing was kept.")

    def fill(self):
        filed = {"engagement": 0, "notification": 0, "application update": 0}
        for row in Email.objects.exclude(provider_id="").select_related("workspace__identity", "queued_by__identity").order_by("pk"):
            if keep(f"engage:{row.pk}", row.address, row.subject, row.html, row.text, provider_id=row.provider_id, kind=row.kind,
                    sent_at=row.sent or row.created, status=DONE.get(row.status, "sent"),
                    identity=row.workspace.identity if row.workspace_id else None, by=row.queued_by):
                filed["engagement"] += 1
        for row in NotificationEmail.objects.exclude(provider_id="").select_related("notice", "recipient__identity").order_by("pk"):
            link = urljoin(f"{settings.PUBLIC_BASE_URL}/", row.notice.link.lstrip("/")) if row.notice.link else ""
            message = row.notice.body or row.notice.title
            when = row.last_attempt or row.created
            if when < BRANDED_SINCE:
                html = str(format_html("<p>{}</p><p>{}</p>", row.notice.title, message))
                if link:
                    html += str(format_html('<p><a href="{}">View details</a></p>', link))
            else:
                html = notice_html(row.notice.title, message, link)
            text = f"{row.notice.title}\n\n{message}" + (f"\n\nView details: {link}" if link else "")
            if keep(f"notice:{row.pk}", row.recipient.identity.email, row.notice.title, html, text, provider_id=row.provider_id,
                    kind="notification", sent_at=when, status=DONE.get(row.status, "sent"), identity=row.recipient.identity):
                filed["notification"] += 1
        for event in PortalEvent.objects.exclude(provider_id="").select_related("application").order_by("pk"):
            if keep(f"portal-event:{event.pk}", event.application.email, "DigiNorth application update",
                    render_to_string("portal/email.html", {"event": event}), event.message, provider_id=event.provider_id,
                    kind="platform", sent_at=event.created, status=DONE.get(event.delivery_status, "sent")):
                filed["application update"] += 1
        for kind, count in filed.items():
            self.stdout.write(f"Filed {count} {kind} email{'s' if count != 1 else ''} in Sent.")
        # These were sent before copies were kept, and their words were not stored, so they cannot be filed faithfully.
        self.stdout.write(f"Not filed (their words were not kept): {RegistrationApproval.objects.exclude(provider_id='').count()} approval emails, "
                          f"{ApplicantIntake.objects.exclude(provider_id='').count()} applicant account links.")
