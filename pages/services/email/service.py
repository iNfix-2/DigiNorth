import hashlib
import logging
from uuid import uuid4

from django.conf import settings
from django.db import transaction
from django.template import Context, Template
from django.utils import timezone

from pages.models import EmailCampaign, EmailCampaignRecipient, EmailMessage, EmailSuppression

from .console_provider import ConsoleEmailProvider
from .provider import EmailProviderError
from .recipients import Recipient, resolve_audience
from .resend_provider import ResendEmailProvider

logger = logging.getLogger(__name__)


class EmailService:
    """The one persistence and delivery boundary for DigiNorth email."""

    @staticmethod
    def provider():
        if settings.EMAIL_PROVIDER == "resend":
            return ResendEmailProvider()
        return ConsoleEmailProvider()

    @staticmethod
    def render(value, context):
        # Django's template engine is deliberately limited to the supplied data;
        # organizers cannot access Python objects or execute arbitrary code.
        return Template(value).render(Context(context, autoescape=True))

    @classmethod
    def queue_transactional(cls, *, message_type, recipient_email, recipient_name, subject, html, text, source_type, source_object_id, idempotency_key, context=None):
        context = context or {}
        defaults = {
            "recipient_name": recipient_name,
            "subject": cls.render(subject, context),
            "body_html": cls.render(html, context),
            "body_text": cls.render(text, context),
            "source_type": source_type,
            "source_object_id": source_object_id,
        }
        return EmailMessage.objects.get_or_create(message_type=message_type, recipient_email=recipient_email.lower(), idempotency_key=idempotency_key, defaults=defaults)

    @classmethod
    def create_campaign(cls, *, creator, title, subject, body_html, body_text, audience_type, recipients, recipient_limit=None, ordering="oldest"):
        available = len(recipients)
        if recipient_limit is not None and (recipient_limit < 1 or recipient_limit > available):
            raise ValueError("Recipient quantity must be between 1 and the available recipient count.")
        selected = recipients[:recipient_limit] if recipient_limit else recipients
        with transaction.atomic():
            campaign = EmailCampaign.objects.create(title=title, subject=subject, body_html=body_html, body_text=body_text, created_by=creator, audience_type=audience_type, recipient_limit=recipient_limit, ordering=ordering, status="queued")
            rows = []
            for recipient in selected:
                token = hashlib.sha256(f"campaign:{campaign.pk}:{recipient.email}".encode()).hexdigest()
                rows.append(EmailCampaignRecipient(campaign=campaign, recipient_email=recipient.email, recipient_name=recipient.name, source_type=recipient.source_type, source_object_id=recipient.source_object_id, status="queued", idempotency_key=f"campaign/{campaign.pk}/{token}", queued_at=timezone.now()))
            EmailCampaignRecipient.objects.bulk_create(rows)
        return campaign

    @classmethod
    def send_message(cls, message):
        if message.status != "sending":
            return message
        try:
            result = cls.provider().send(to=message.recipient_email, subject=message.subject, html=message.body_html, text=message.body_text, idempotency_key=message.idempotency_key)
        except EmailProviderError as exc:
            message.status, message.failed_at, message.failure_reason = "failed", timezone.now(), str(exc)
        except Exception:
            logger.exception("Unexpected email provider failure")
            message.status, message.failed_at, message.failure_reason = "failed", timezone.now(), "Unexpected provider failure."
        else:
            message.status, message.sent_at, message.provider_message_id = "sent", timezone.now(), result.message_id
        message.save(update_fields=["status", "sent_at", "provider_message_id", "failed_at", "failure_reason"])
        return message

    @classmethod
    def send_campaign_recipient(cls, recipient):
        if recipient.status != "sending":
            return recipient
        if EmailSuppression.objects.filter(email__iexact=recipient.recipient_email).exists():
            recipient.status = "skipped"
            recipient.failure_reason = "Address is suppressed."
            recipient.save(update_fields=["status", "failure_reason"])
            return recipient
        context = {"full_name": recipient.recipient_name, "preferred_name": recipient.recipient_name, "recipient_email": recipient.recipient_email}
        try:
            result = cls.provider().send(to=recipient.recipient_email, subject=cls.render(recipient.campaign.subject, context), html=cls.render(recipient.campaign.body_html, context), text=cls.render(recipient.campaign.body_text, context), idempotency_key=recipient.idempotency_key)
        except EmailProviderError as exc:
            recipient.status, recipient.failed_at, recipient.failure_reason = "failed", timezone.now(), str(exc)
        except Exception:
            logger.exception("Unexpected campaign provider failure")
            recipient.status, recipient.failed_at, recipient.failure_reason = "failed", timezone.now(), "Unexpected provider failure."
        else:
            recipient.status, recipient.sent_at, recipient.provider_message_id = "sent", timezone.now(), result.message_id
        recipient.save()
        return recipient

    @classmethod
    def process_queue(cls, limit=100):
        """Atomically claim rows before sending so concurrent workers cannot send twice."""
        processed = 0
        message_ids = list(EmailMessage.objects.filter(status="queued").order_by("created_at").values_list("pk", flat=True)[:limit])
        for pk in message_ids:
            if EmailMessage.objects.filter(pk=pk, status="queued").update(status="sending"):
                cls.send_message(EmailMessage.objects.get(pk=pk)); processed += 1
        remaining = max(limit - processed, 0)
        recipient_ids = list(EmailCampaignRecipient.objects.filter(status__in=("queued", "pending")).order_by("created_at").values_list("pk", flat=True)[:remaining])
        for pk in recipient_ids:
            if EmailCampaignRecipient.objects.filter(pk=pk, status__in=("queued", "pending")).update(status="sending"):
                cls.send_campaign_recipient(EmailCampaignRecipient.objects.select_related("campaign").get(pk=pk)); processed += 1
        return processed

    @staticmethod
    def recipients_for(audience, ordering="oldest"):
        return resolve_audience(audience, ordering=ordering)
