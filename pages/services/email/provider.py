from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class ProviderResult:
    message_id: str


class EmailProviderError(Exception):
    pass


class EmailProvider(Protocol):
    def send(self, *, to: str, subject: str, html: str, text: str, idempotency_key: str) -> ProviderResult: ...
