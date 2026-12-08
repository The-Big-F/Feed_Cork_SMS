import hashlib
import hmac
import json
import time
from dataclasses import replace

import httpx
from fastapi.testclient import TestClient

from app.importer import import_csv
from app.main import create_app
from app.providers.android_gateway import AndroidGatewayProvider, valid_gateway_signature

KEY = "signing-key"


def _sign(body: bytes, ts: str) -> str:
    return hmac.new(KEY.encode(), body + ts.encode(), hashlib.sha256).hexdigest()


def _provider(handler):
    return AndroidGatewayProvider("", "user", "pass", client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_send_uses_cloud_api_and_textmessage():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["json"] = json.loads(request.content)
        seen["auth"] = request.headers["authorization"]
        return httpx.Response(202, json={"id": "abc", "status": "queued"})

    result = _provider(handler).send("+353850000001", "hello")
    assert result.ok and result.provider_id == "abc"
    assert seen["url"] == "https://api.sms-gate.app/3rdparty/v1/messages"
    assert seen["json"]["textMessage"] == {"text": "hello"}
    assert seen["json"]["phoneNumbers"] == ["+353850000001"]
    assert seen["auth"].startswith("Basic ")


def test_send_error_reported():
    result = _provider(lambda r: httpx.Response(401, json={"message": "unauthorized"})).send("+353850000001", "x")
    assert not result.ok and result.error == "unauthorized"


def test_send_network_error_reported():
    def boom(request):
        raise httpx.ConnectError("offline")

    result = _provider(boom).send("+353850000001", "x")
    assert not result.ok and "unreachable" in result.error


def test_signature():
    body, ts = b'{"a":1}', str(int(time.time()))
    assert valid_gateway_signature(KEY, body, ts, _sign(body, ts))
    assert not valid_gateway_signature(KEY, body + b" ", ts, _sign(body, ts))
    old = str(int(time.time()) - 3600)
    assert not valid_gateway_signature(KEY, body, old, _sign(body, old))
    assert not valid_gateway_signature(KEY, body, "nonsense", "x")


def _event(sender, message):
    return json.dumps({"event": "sms:received", "payload": {
        "messageId": "m1", "message": message, "sender": sender, "simNumber": 1}}).encode()


def _post(client, body, sign=True):
    ts = str(int(time.time()))
    headers = {"X-Timestamp": ts, "X-Signature": _sign(body, ts) if sign else "bad",
               "Content-Type": "application/json"}
    return client.post("/webhooks/android/sms", content=body, headers=headers)


def _client(settings):
    client = TestClient(create_app(replace(settings, android_gateway_signing_key=KEY)))
    import_csv(client.app.state.conn, "first_name,phone,sms_consent\nAnn,0860000005,yes\n")
    return client


def test_webhook_stop_from_client(settings):
    client = _client(settings)
    r = _post(client, _event("0860000005", "STOP"))
    assert r.status_code == 200 and r.json()["intent"] == "stop"
    assert client.app.state.conn.execute("SELECT opted_out_at FROM clients").fetchone()[0]


def test_webhook_rejects_bad_signature(settings):
    assert _post(_client(settings), _event("0860000005", "STOP"), sign=False).status_code == 403


def test_webhook_drops_texts_from_non_clients(settings):
    client = _client(settings)
    r = _post(client, _event("+353870001111", "Your bank code is 123456"))
    assert r.status_code == 200 and r.json()["intent"] is None
    assert client.app.state.conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 0


def test_webhook_disabled_without_key(settings):
    client = TestClient(create_app(settings))
    assert _post(client, _event("0860000005", "YES")).status_code == 503
