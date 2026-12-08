"""Twilio Programmable Messaging via its REST API (no SDK needed)."""
from __future__ import annotations

import base64
import hashlib
import hmac
from collections.abc import Mapping

import httpx

from .base import SendResult

API = "https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json"


class TwilioProvider:
    name = "twilio"

    def __init__(self, account_sid: str, auth_token: str, from_number: str,
                 client: httpx.Client | None = None) -> None:
        if not (account_sid and auth_token and from_number):
            raise ValueError("TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN and TWILIO_FROM_NUMBER are required")
        self.account_sid = account_sid
        self.auth_token = auth_token
        self.from_number = from_number
        self._client = client or httpx.Client(timeout=15)

    def send(self, to_e164: str, body: str) -> SendResult:
        resp = self._client.post(
            API.format(sid=self.account_sid),
            data={"To": to_e164, "From": self.from_number, "Body": body},
            auth=(self.account_sid, self.auth_token),
        )
        data = resp.json() if resp.content else {}
        if resp.status_code >= 400:
            return SendResult(ok=False, status="failed",
                              error=f"{data.get('code')}: {data.get('message')}")
        return SendResult(ok=True, provider_id=data.get("sid"), status=data.get("status", "queued"))


def valid_twilio_signature(auth_token: str, url: str, params: Mapping[str, str],
                           signature: str) -> bool:
    """Check X-Twilio-Signature so nobody else can fake STOPs or replies.

    Algorithm: HMAC-SHA1 over the full URL followed by each POST param
    name+value sorted by name, base64-encoded.
    """
    payload = url + "".join(f"{k}{params[k]}" for k in sorted(params))
    digest = hmac.new(auth_token.encode(), payload.encode(), hashlib.sha1).digest()
    expected = base64.b64encode(digest).decode()
    return hmac.compare_digest(expected, signature or "")
