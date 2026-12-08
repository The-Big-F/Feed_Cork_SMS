"""Feed Cork SMS: web app entry point.

Run:  uvicorn app.main:app --reload
"""
from __future__ import annotations

import json
import logging
import sqlite3
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from .appointments import (InvalidDate, add_appointment, day_summary, due_reminders,
                           now_local, parse_local, send_due_reminders)
from .config import Settings, get_settings
from .db import APPOINTMENT_STATUSES, can_receive_sms, connect
from .importer import import_csv
from .inbound import handle_inbound
from .phone import mask
from .providers import SmsProvider, make_provider
from .providers.android_gateway import valid_gateway_signature
from .providers.twilio import valid_twilio_signature

logging.basicConfig(level=logging.INFO)

TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
TEMPLATES.env.filters["mask"] = mask


def create_app(settings: Settings | None = None, provider: SmsProvider | None = None) -> FastAPI:
    settings = settings or get_settings()
    conn = connect(settings.database_path)
    app = FastAPI(title="Feed Cork SMS")
    app.state.settings = settings
    app.state.conn = conn
    app.state.provider = provider or make_provider(settings)

    def db() -> sqlite3.Connection:
        return app.state.conn

    def dashboard_context(conn: sqlite3.Connection, report=None, error=None) -> dict:
        clients = conn.execute("SELECT * FROM clients ORDER BY first_name").fetchall()
        today = now_local().strftime("%Y-%m-%d")
        days = conn.execute(
            "SELECT substr(starts_at, 1, 10) AS day, COUNT(*) AS total, "
            "SUM(status = 'confirmed') AS confirmed, SUM(status = 'cancelled') AS cancelled "
            "FROM appointments WHERE substr(starts_at, 1, 10) >= ? GROUP BY day ORDER BY day LIMIT 14",
            (today,)).fetchall()
        attention = conn.execute(
            "SELECT m.*, c.first_name FROM messages m LEFT JOIN clients c ON c.id = m.client_id "
            "WHERE m.direction = 'in' AND m.handled_at IS NULL ORDER BY m.id").fetchall()
        return {
            "clients": [c for c in clients],
            "reachable": sum(1 for c in clients if can_receive_sms(c)),
            "opted_out": sum(1 for c in clients if c["opted_out_at"]),
            "provider": app.state.provider.name,
            "days": days,
            "attention": attention,
            "due": len(due_reminders(conn)),
            "report": report,
            "error": error,
        }

    @app.get("/", response_class=HTMLResponse)
    def dashboard(request: Request, conn: sqlite3.Connection = Depends(db)):
        return TEMPLATES.TemplateResponse(request, "dashboard.html", dashboard_context(conn))

    @app.post("/import", response_class=HTMLResponse)
    async def import_clients(request: Request, file: UploadFile = File(...),
                             conn: sqlite3.Connection = Depends(db)):
        raw = await file.read()
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("cp1252")  # Excel on Windows
        report = import_csv(conn, text, region=settings.default_region,
                            source=f"csv:{file.filename}")
        return TEMPLATES.TemplateResponse(request, "dashboard.html", dashboard_context(conn, report))

    @app.post("/appointments", response_class=HTMLResponse)
    def create_appointment(request: Request, client_id: int = Form(...), starts_at: str = Form(...),
                           conn: sqlite3.Connection = Depends(db)):
        try:
            add_appointment(conn, client_id, parse_local(starts_at))
        except InvalidDate as exc:
            return TEMPLATES.TemplateResponse(request, "dashboard.html",
                                              dashboard_context(conn, error=str(exc)), status_code=400)
        return RedirectResponse("/", status_code=303)

    @app.post("/appointments/{appointment_id}/status")
    def set_appointment_status(appointment_id: int, status: str = Form(...),
                               conn: sqlite3.Connection = Depends(db)):
        if status not in APPOINTMENT_STATUSES:
            raise HTTPException(status_code=400, detail="unknown status")
        row = conn.execute("SELECT starts_at FROM appointments WHERE id = ?", (appointment_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404)
        conn.execute("UPDATE appointments SET status = ? WHERE id = ?", (status, appointment_id))
        conn.commit()
        return RedirectResponse(f"/days/{row['starts_at'][:10]}", status_code=303)

    @app.get("/days/{day}", response_class=HTMLResponse)
    def day_view(request: Request, day: str, conn: sqlite3.Connection = Depends(db)):
        return TEMPLATES.TemplateResponse(request, "day.html", day_summary(conn, day))

    @app.post("/reminders/send")
    def send_reminders(conn: sqlite3.Connection = Depends(db)):
        send_due_reminders(conn, app.state.provider)
        return RedirectResponse("/", status_code=303)

    @app.post("/messages/{message_id}/handled")
    def mark_handled(message_id: int, conn: sqlite3.Connection = Depends(db)):
        conn.execute("UPDATE messages SET handled_at = datetime('now') WHERE id = ?", (message_id,))
        conn.commit()
        return RedirectResponse("/", status_code=303)

    @app.post("/clients/{client_id}/delete")
    def delete_client(client_id: int, conn: sqlite3.Connection = Depends(db)):
        """GDPR right to erasure: removes the client; their message log keeps
        no link to them (client_id set to NULL)."""
        conn.execute("UPDATE messages SET phone_e164 = 'erased', body = '[erased]' "
                     "WHERE client_id = ?", (client_id,))
        conn.execute("DELETE FROM clients WHERE id = ?", (client_id,))
        conn.commit()
        return RedirectResponse("/", status_code=303)

    # ---- Inbound SMS -----------------------------------------------------

    @app.get("/simulator", response_class=HTMLResponse)
    def simulator(request: Request, conn: sqlite3.Connection = Depends(db)):
        clients = conn.execute("SELECT * FROM clients ORDER BY first_name").fetchall()
        messages = conn.execute(
            "SELECT m.*, c.first_name FROM messages m LEFT JOIN clients c ON c.id = m.client_id "
            "ORDER BY m.id DESC LIMIT 50").fetchall()
        return TEMPLATES.TemplateResponse(request, "simulator.html", {
            "clients": clients, "messages": messages,
        })

    @app.post("/simulator")
    def simulate_inbound(from_number: str = Form(...), body: str = Form(...),
                         conn: sqlite3.Connection = Depends(db)):
        handle_inbound(conn, from_number, body, provider="simulator",
                       region=settings.default_region)
        return RedirectResponse("/simulator", status_code=303)

    @app.post("/webhooks/twilio/sms")
    async def twilio_inbound(request: Request, conn: sqlite3.Connection = Depends(db)):
        form = {k: str(v) for k, v in (await request.form()).items()}
        if settings.twilio_auth_token:
            url = str(request.url)
            sig = request.headers.get("X-Twilio-Signature", "")
            if not valid_twilio_signature(settings.twilio_auth_token, url, form, sig):
                raise HTTPException(status_code=403, detail="bad signature")
        handle_inbound(conn, form.get("From", ""), form.get("Body", ""),
                       provider="twilio", provider_id=form.get("MessageSid"),
                       region=settings.default_region)
        # Empty TwiML: no auto-reply yet (Twilio's own STOP handling still applies).
        return Response('<?xml version="1.0" encoding="UTF-8"?><Response/>',
                        media_type="application/xml")

    @app.post("/webhooks/android/sms")
    async def android_inbound(request: Request, conn: sqlite3.Connection = Depends(db)):
        """Incoming SMS from SMS Gateway for Android (event sms:received)."""
        key = settings.android_gateway_signing_key
        if not key:
            raise HTTPException(status_code=503, detail="ANDROID_GATEWAY_SIGNING_KEY not set")
        raw = await request.body()
        if not valid_gateway_signature(key, raw, request.headers.get("X-Timestamp", ""),
                                       request.headers.get("X-Signature", "")):
            raise HTTPException(status_code=403, detail="bad signature")
        event = json.loads(raw)
        if event.get("event") != "sms:received":
            return {"ok": True, "ignored": event.get("event")}
        payload = event.get("payload") or {}
        intent = handle_inbound(conn, payload.get("sender", ""), payload.get("message", ""),
                                provider="android", provider_id=payload.get("messageId"),
                                region=settings.default_region, ignore_unknown=True)
        return {"ok": True, "intent": intent.value if intent else None}

    @app.get("/healthz")
    def healthz():
        return {"ok": True}

    return app


app = create_app()
