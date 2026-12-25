import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.conf import settings

from .provider import EmailProviderError, ProviderResult


class ResendEmailProvider:
    endpoint = "https://api.resend.com/emails"

    def send(self, *, to, subject, html, text, idempotency_key):
        if not settings.RESEND_API_KEY:
            raise EmailProviderError("Resend is not configured.")
        payload = json.dumps({"from": settings.EMAIL_FROM, "to": [to], "subject": subject, "html": html, "text": text, "reply_to": settings.DEFAULT_REPLY_TO_EMAIL or None}).encode()
        request = Request(self.endpoint, data=payload, headers={"Authorization": f"Bearer {settings.RESEND_API_KEY}", "Content-Type": "application/json", "Idempotency-Key": idempotency_key}, method="POST")
        try:
            with urlopen(request, timeout=15) as response:
                data = json.loads(response.read().decode())
        except HTTPError as exc:
            raise EmailProviderError(f"Resend rejected the message ({exc.code}).") from exc
        except URLError as exc:
            raise EmailProviderError("Resend could not be reached.") from exc
        message_id = data.get("id")
        if not message_id:
            raise EmailProviderError("Resend did not return a message ID.")
        return ProviderResult(message_id=message_id)
