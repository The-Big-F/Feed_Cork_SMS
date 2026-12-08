"""SMS Gateway for Android (https://sms-gate.app, open source).

An ordinary Android phone with an Irish SIM sends and receives the texts, so
clients see a normal local number they already know and reply for free.

Modes:
* Cloud  (default): base URL https://api.sms-gate.app/3rdparty/v1. The phone
  keeps a connection to the relay; our server never needs to reach the phone.
* Local / Private server: point ANDROID_GATEWAY_URL at the phone or your own
  relay instead.
"""
from __future__ import annotations

import hashlib
import hmac
import sys
import time

import httpx

from .base import SendResult

CLOUD_URL = "https://api.sms-gate.app/3rdparty/v1"


class AndroidGatewayProvider:
    name = "android"

    def __init__(self, base_url: str, username: str, password: str,
                 client: httpx.Client | None = None) -> None:
        if not (username and password):
            raise ValueError("ANDROID_GATEWAY_USERNAME and ANDROID_GATEWAY_PASSWORD are required")
        self.base_url = (base_url or CLOUD_URL).rstrip("/")
        self.auth = (username, password)
        self._client = client or httpx.Client(timeout=15)

    def send(self, to_e164: str, body: str) -> SendResult:
        try:
            resp = self._client.post(
                f"{self.base_url}/messages",
                json={"textMessage": {"text": body}, "phoneNumbers": [to_e164], "ttl": 6 * 3600},
                auth=self.auth,
            )
        except httpx.HTTPError as exc:
            return SendResult(ok=False, status="failed", error=f"gateway unreachable: {exc}")
        data = resp.json() if resp.content else {}
        if resp.status_code >= 400:
            return SendResult(ok=False, status="failed",
                              error=data.get("message") or data.get("error") or f"HTTP {resp.status_code}")
        return SendResult(ok=True, provider_id=data.get("id"),
                          status=data.get("status") or data.get("state") or "queued")

    def register_webhook(self, url: str) -> dict:
        """Ask the gateway to POST incoming SMS to our /webhooks/android/sms."""
        resp = self._client.post(f"{self.base_url}/webhooks",
                                 json={"url": url, "event": "sms:received"}, auth=self.auth)
        resp.raise_for_status()
        return resp.json()


def valid_gateway_signature(signing_key: str, raw_body: bytes, timestamp: str, signature: str,
                            *, now: float | None = None, max_skew: int = 300) -> bool:
    """X-Signature = hex(HMAC-SHA256(key, raw_body + X-Timestamp)); reject stale timestamps."""
    try:
        ts = int(timestamp)
    except (TypeError, ValueError):
        return False
    if abs((now if now is not None else time.time()) - ts) > max_skew:
        return False
    expected = hmac.new(signing_key.encode(), raw_body + timestamp.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, (signature or "").lower())


if __name__ == "__main__":  # python -m app.providers.android_gateway register https://.../webhooks/android/sms
    from ..config import get_settings

    if len(sys.argv) != 3 or sys.argv[1] != "register":
        sys.exit("usage: python -m app.providers.android_gateway register <public webhook URL>")
    s = get_settings()
    gw = AndroidGatewayProvider(s.android_gateway_url, s.android_gateway_username, s.android_gateway_password)
    print(gw.register_webhook(sys.argv[2]))
