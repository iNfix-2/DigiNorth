import logging
from uuid import uuid4

from .provider import ProviderResult

logger = logging.getLogger(__name__)


class ConsoleEmailProvider:
    def send(self, *, to, subject, html, text, idempotency_key):
        logger.info("Console email to=%s subject=%s idempotency_key=%s", to, subject, idempotency_key)
        return ProviderResult(message_id=f"console-{uuid4()}")
