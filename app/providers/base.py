from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class SendResult:
    ok: bool
    provider_id: str | None = None
    status: str = "queued"
    error: str | None = None


class SmsProvider(Protocol):
    name: str

    def send(self, to_e164: str, body: str) -> SendResult:
        ...
