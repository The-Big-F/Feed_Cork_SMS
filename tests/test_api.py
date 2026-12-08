import base64
import hashlib
import hmac
from dataclasses import replace
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
from app.providers.twilio import valid_twilio_signature

SAMPLE = Path(__file__).parent.parent / "sample_data" / "clients_sample.csv"


def _client(settings):
    return TestClient(create_app(settings))


def test_import_and_dashboard(settings):
    client = _client(settings)
    r = client.post("/import", files={"file": ("clients.csv", SAMPLE.read_bytes(), "text/csv")})
    assert r.status_code == 200
    assert "Imported: <b>3</b>" in r.text
    assert "Appointments added: 3" in r.text
    assert "+353850000001" not in r.text  # numbers are masked in the UI


def test_simulator_stop_flow(settings):
    client = _client(settings)
    client.post("/import", files={"file": ("c.csv", SAMPLE.read_bytes(), "text/csv")})
    r = client.post("/simulator", data={"from_number": "+353850000001", "body": "STOP"})
    assert r.status_code == 200  # followed redirect to /simulator
    assert "stop" in r.text
    assert "opted out" in client.get("/").text


def test_erase_client(settings):
    client = _client(settings)
    client.post("/import", files={"file": ("c.csv", SAMPLE.read_bytes(), "text/csv")})
    client.post("/simulator", data={"from_number": "+353850000001", "body": "yes"})
    conn = client.app.state.conn
    cid = conn.execute("SELECT id FROM clients WHERE phone_e164='+353850000001'").fetchone()[0]
    client.post(f"/clients/{cid}/delete")
    assert conn.execute("SELECT COUNT(*) FROM clients WHERE id=?", (cid,)).fetchone()[0] == 0
    assert "+353850000001" not in "\n".join(conn.iterdump())


def _sign(token, url, params):
    payload = url + "".join(f"{k}{params[k]}" for k in sorted(params))
    return base64.b64encode(hmac.new(token.encode(), payload.encode(), hashlib.sha1).digest()).decode()


def test_twilio_signature_helper():
    params = {"From": "+353850000001", "Body": "YES"}
    sig = _sign("secret", "https://example.org/hook", params)
    assert valid_twilio_signature("secret", "https://example.org/hook", params, sig)
    assert not valid_twilio_signature("secret", "https://example.org/hook", params, "bad")


def test_twilio_webhook_rejects_unsigned(settings):
    client = _client(replace(settings, twilio_auth_token="secret"))
    r = client.post("/webhooks/twilio/sms", data={"From": "+353850000001", "Body": "STOP"})
    assert r.status_code == 403


def test_twilio_webhook_accepts_signed(settings):
    client = _client(replace(settings, twilio_auth_token="secret"))
    params = {"From": "+353850000001", "Body": "YES", "MessageSid": "SM123"}
    url = "http://testserver/webhooks/twilio/sms"
    r = client.post("/webhooks/twilio/sms", data=params,
                    headers={"X-Twilio-Signature": _sign("secret", url, params)})
    assert r.status_code == 200 and "<Response/>" in r.text


def test_book_appointment_and_day_page(settings):
    client = _client(settings)
    client.post("/import", files={"file": ("c.csv", SAMPLE.read_bytes(), "text/csv")})
    r = client.get("/days/2026-12-15")
    assert r.status_code == 200 and "Aoife" in r.text and "Mary" not in r.text
    cid = client.app.state.conn.execute("SELECT id FROM clients WHERE first_name='Piotr'").fetchone()[0]
    r = client.post("/appointments", data={"client_id": cid, "starts_at": "2026-12-18T09:15"})
    assert r.status_code == 200
    assert "09:15" in client.get("/days/2026-12-18").text


def test_bad_appointment_date_shows_error(settings):
    client = _client(settings)
    client.post("/import", files={"file": ("c.csv", SAMPLE.read_bytes(), "text/csv")})
    r = client.post("/appointments", data={"client_id": 1, "starts_at": "soon"})
    assert r.status_code == 400 and "cannot read date" in r.text
