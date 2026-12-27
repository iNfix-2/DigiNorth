from datetime import timedelta

import time

import resend
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from urllib.parse import urljoin
from django.db.models import Q
from config.people.models import RegistrationApproval

from config.operations.models import NotificationEmail


class Command(BaseCommand):
    help = "Process pending optional notification emails through Resend."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=25)
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--applications-only", action="store_true")

    def handle(self, *args, **options):
        if not options["dry_run"] and (not settings.RESEND_API_KEY or not settings.RESEND_FROM_EMAIL):
            self.stderr.write("Notification email delivery is not configured; no emails were sent.")
            return
        now = timezone.now()
        # A worker can die after claiming a row but before recording Resend's response.
        # Return only clearly stale claims to the retry queue; the idempotency key remains
        # stable, so Resend can still collapse a repeated provider request.
        if not options["dry_run"]:
            NotificationEmail.objects.filter(
                status=NotificationEmail.Status.PROCESSING,
                last_attempt__lt=now - timedelta(minutes=15),
            ).update(status=NotificationEmail.Status.PENDING, next_retry=now)
        queue = NotificationEmail.objects.all()
        if options["applications_only"]:
            queue = queue.filter(notice__kind="application", notice__event_key__startswith="portal:")
        candidates = queue.filter(
            status=NotificationEmail.Status.PENDING, scheduled_for__lte=now,
        ).filter(Q(next_retry__isnull=True) | Q(next_retry__lte=now)).order_by("pk").values_list("pk", flat=True)[:max(1, min(options["limit"], 200))]
        sent = failed = 0
        for row_id in candidates:
            # Claim each row transactionally so two scheduler instances cannot send it twice.
            with transaction.atomic():
                row = NotificationEmail.objects.select_for_update().select_related("recipient__identity", "notice").filter(
                    pk=row_id, status=NotificationEmail.Status.PENDING,
                ).filter(Q(next_retry__isnull=True) | Q(next_retry__lte=now)).first()
                if row is None:
                    continue
                if not options["dry_run"]:
                    if RegistrationApproval.objects.filter(intake__email__iexact=row.recipient.identity.email,
                                                           delivery__in=["bounced", "complained", "suppressed"]).exists():
                        row.status = NotificationEmail.Status.SUPPRESSED
                        row.error = "Address suppressed after an approval delivery failure."
                        row.save(update_fields=["status", "error"])
                        continue
                    row.status = NotificationEmail.Status.PROCESSING
                    row.attempts += 1
                    row.last_attempt = now
                    row.save(update_fields=["status", "attempts", "last_attempt"])
            if options["dry_run"]:
                self.stdout.write(f"Would send {row.pk} to {row.recipient.identity.email}")
                continue
            try:
                resend.api_key = settings.RESEND_API_KEY
                link = urljoin(f"{settings.PUBLIC_BASE_URL}/", row.notice.link.lstrip("/")) if row.notice.link else ""
                message = row.notice.body or row.notice.title
                from config.engage.emails import notice_html
                html = notice_html(row.notice.title, message, link)
                result = resend.Emails.send({"from": settings.RESEND_FROM_EMAIL,
                    "to": [row.recipient.identity.email], "subject": row.notice.title,
                    "html": html, "text": f"{row.notice.title}\n\n{message}" + (f"\n\nView details: {link}" if link else "")},
                    {"idempotency_key": row.dedupe_key})
                row.status = NotificationEmail.Status.ACCEPTED
                row.provider_id = getattr(result, "id", "") or (result.get("id", "") if isinstance(result, dict) else "")
                row.error = ""
                row.save(update_fields=["status", "provider_id", "error"])
                from config.engage.sent import keep
                keep(f"notice:{row.pk}", row.recipient.identity.email, row.notice.title, html,
                     f"{row.notice.title}\n\n{message}" + (f"\n\nView details: {link}" if link else ""),
                     provider_id=row.provider_id, kind="notification", identity=row.recipient.identity)
                sent += 1
            except Exception as error:
                row.status = NotificationEmail.Status.FAILED if row.attempts >= 3 else NotificationEmail.Status.PENDING
                row.next_retry = now + timedelta(minutes=2 ** row.attempts)
                # Provider messages can reflect request details; do not retain them in operational records.
                row.error = f"Provider delivery failed ({type(error).__name__})."
                row.save(update_fields=["status", "next_retry", "error"])
                failed += 1
            time.sleep(float(getattr(settings, "MAIL_SEND_INTERVAL", 0.55)))
        self.stdout.write(self.style.SUCCESS(f"Processed {sent + failed} notification emails. Sent {sent}, failed {failed}."))
