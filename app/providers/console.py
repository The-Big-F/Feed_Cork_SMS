"""Development provider: sends nothing, logs the message and keeps it in memory."""
from __future__ import annotations

import logging
import uuid

from ..phone import mask
from .base import SendResult

log = logging.getLogger("feedcork.sms")


class ConsoleProvider:
    name = "console"

    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []

    def send(self, to_e164: str, body: str) -> SendResult:
        self.sent.append((to_e164, body))
        log.info("[console SMS] to %s: %s", mask(to_e164), body)
        return SendResult(ok=True, provider_id=f"console-{uuid.uuid4().hex[:12]}", status="sent")
