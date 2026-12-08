"""Feed Cork SMS: web app entry point.

Run:  uvicorn app.main:app --reload
"""
from __future__ import annotations

import logging
import sqlite3
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from .config import Settings, get_settings
from .db import can_receive_sms, connect
from .importer import import_csv
from .inbound import handle_inbound
from .phone import mask
from .providers.twilio import valid_twilio_signature

logging.basicConfig(level=logging.INFO)

TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
TEMPLATES.env.filters["mask"] = mask


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    conn = connect(settings.database_path)
    app = FastAPI(title="Feed Cork SMS")
    app.state.settings = settings
    app.state.conn = conn

    def db() -> sqlite3.Connection:
        return app.state.conn

    @app.get("/", response_class=HTMLResponse)
    def dashboard(request: Request, conn: sqlite3.Connection = Depends(db)):
        clients = conn.execute("SELECT * FROM clients ORDER BY first_name").fetchall()
        reachable = sum(1 for c in clients if can_receive_sms(c))
        return TEMPLATES.TemplateResponse(request, "dashboard.html", {
            "clients": clients,
            "reachable": reachable,
            "opted_out": sum(1 for c in clients if c["opted_out_at"]),
            "provider": settings.sms_provider,
            "report": None,
        })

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
        clients = conn.execute("SELECT * FROM clients ORDER BY first_name").fetchall()
        return TEMPLATES.TemplateResponse(request, "dashboard.html", {
            "clients": clients,
            "reachable": sum(1 for c in clients if can_receive_sms(c)),
            "opted_out": sum(1 for c in clients if c["opted_out_at"]),
            "provider": settings.sms_provider,
            "report": report,
        })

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

    @app.get("/healthz")
    def healthz():
        return {"ok": True}

    return app


app = create_app()
