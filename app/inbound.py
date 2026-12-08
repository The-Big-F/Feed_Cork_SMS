"""Understanding replies from clients.

STOP must work immediately and in any reasonable spelling: it is a legal
requirement (ePrivacy / ComReg) and a matter of trust with vulnerable clients.
"""
from __future__ import annotations

import re
import sqlite3
from enum import Enum

from .appointments import next_appointment
from .db import now_iso
from .phone import InvalidPhone, to_e164


class Intent(str, Enum):
    STOP = "stop"
    START = "start"
    YES = "yes"
    NO = "no"
    UNKNOWN = "unknown"


_KEYWORDS = {
    Intent.STOP: {"stop", "stopall", "unsubscribe", "cancel", "end", "quit", "optout", "opt-out"},
    Intent.START: {"start", "unstop", "subscribe"},
    Intent.YES: {"yes", "y", "yeah", "yep", "yup", "ok", "okay", "coming", "tá", "ta", "tak", "da", "oui", "si", "sí"},
    Intent.NO: {"no", "n", "nope", "not", "cant", "can't", "cannot", "nie", "níl", "nil", "non", "net"},
}


def classify(body: str) -> Intent:
    """Look at the first word only: 'Yes see you Thursday' -> YES."""
    words = re.findall(r"[\w'\-]+", (body or "").lower())
    if not words:
        return Intent.UNKNOWN
    first = words[0]
    for intent, keywords in _KEYWORDS.items():
        if first in keywords:
            return intent
    return Intent.UNKNOWN


def handle_inbound(conn: sqlite3.Connection, from_number: str, body: str,
                   *, provider: str, provider_id: str | None = None,
                   region: str = "IE", ignore_unknown: bool = False) -> Intent | None:
    """Record an inbound SMS and apply its effect. Returns the detected intent.

    With ignore_unknown=True, texts from numbers that aren't clients are not
    stored at all and None is returned. A gateway phone also receives bank
    codes, family texts and so on; those are none of the app's business.
    """
    try:
        phone = to_e164(from_number, region, require_mobile=False)
    except InvalidPhone:
        phone = from_number
    intent = classify(body)
    client = conn.execute("SELECT * FROM clients WHERE phone_e164 = ?", (phone,)).fetchone()
    client_id = client["id"] if client else None
    if client is None and ignore_unknown:
        return None

    appointment_id = None
    handled = intent in (Intent.STOP, Intent.START)

    if client is not None:
        if intent is Intent.STOP and client["opted_out_at"] is None:
            conn.execute("UPDATE clients SET opted_out_at = ? WHERE id = ?", (now_iso(), client_id))
        elif intent is Intent.START:
            conn.execute(
                "UPDATE clients SET opted_out_at = NULL, sms_consent = 1, consent_at = ?, "
                "consent_source = 'sms-start' WHERE id = ?",
                (now_iso(), client_id),
            )
        elif intent in (Intent.YES, Intent.NO):
            appt = next_appointment(conn, client_id)
            if appt is not None:
                appointment_id = appt["id"]
                new_status = "confirmed" if intent is Intent.YES else "cancelled"
                conn.execute("UPDATE appointments SET status = ? WHERE id = ?", (new_status, appointment_id))
                handled = True

    # Anything not handled automatically (questions, "can I come Friday instead?")
    # stays open for a volunteer on the dashboard.
    conn.execute(
        "INSERT INTO messages (client_id, direction, phone_e164, body, provider, provider_id, "
        "status, intent, appointment_id, handled_at, created_at) "
        "VALUES (?, 'in', ?, ?, ?, ?, 'received', ?, ?, ?, ?)",
        (client_id, phone, body, provider, provider_id, intent.value, appointment_id,
         now_iso() if handled else None, now_iso()),
    )
    conn.commit()
    return intent
