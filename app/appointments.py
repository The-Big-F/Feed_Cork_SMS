"""Appointments and the reminders sent before them.

Feed Cork gives each client a next appointment (today on a paper flyer).
The app texts a reminder the day before, from the number clients already
know, and lets them reply YES / NO.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from .db import can_receive_sms, now_iso
from .providers.base import SmsProvider

TZ = ZoneInfo("Europe/Dublin")
DEFAULT_LEAD = timedelta(hours=24)

# Kept under 160 GSM-7 characters for a typical first name, so it is one SMS.
REMINDER_TEMPLATE = (
    "Hi {name}, a reminder from Feed Cork: your appointment is {day} at {time}. "
    "Reply YES if you're coming or NO if you can't. Reply STOP to stop texts."
)

_INPUT_FORMATS = ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%d/%m/%Y %H:%M", "%d/%m/%Y %H.%M", "%d.%m.%Y %H:%M")


class InvalidDate(ValueError):
    pass


def parse_local(raw: str) -> datetime:
    """Parse a local Irish date/time as typed by staff or exported by Excel."""
    raw = (raw or "").strip()
    for fmt in _INPUT_FORMATS:
        try:
            return datetime.strptime(raw, fmt)
        except ValueError:
            continue
    raise InvalidDate(f"cannot read date/time {raw!r} (use e.g. 15/12/2026 10:30)")


def to_db(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M")


def now_local() -> datetime:
    return datetime.now(TZ).replace(tzinfo=None, second=0, microsecond=0)


def add_appointment(conn: sqlite3.Connection, client_id: int, starts_at: datetime) -> int | None:
    cur = conn.execute(
        "INSERT OR IGNORE INTO appointments (client_id, starts_at, created_at) VALUES (?, ?, ?)",
        (client_id, to_db(starts_at), now_iso()),
    )
    conn.commit()
    return cur.lastrowid if cur.rowcount else None


def next_appointment(conn: sqlite3.Connection, client_id: int, now: datetime | None = None):
    """The client's next appointment that a YES/NO reply would be about."""
    now = now or now_local()
    return conn.execute(
        "SELECT * FROM appointments WHERE client_id = ? AND starts_at >= ? "
        "AND status IN ('booked', 'confirmed', 'cancelled') ORDER BY starts_at LIMIT 1",
        (client_id, to_db(now - timedelta(hours=3))),
    ).fetchone()


def render_reminder(first_name: str, starts_at: datetime) -> str:
    return REMINDER_TEMPLATE.format(
        name=first_name,
        day=starts_at.strftime("%A %d %B").replace(" 0", " "),
        time=starts_at.strftime("%H:%M"),
    )


def due_reminders(conn: sqlite3.Connection, now: datetime | None = None,
                  lead: timedelta = DEFAULT_LEAD) -> list[sqlite3.Row]:
    """Booked appointments starting within `lead` that haven't been reminded."""
    now = now or now_local()
    rows = conn.execute(
        "SELECT a.*, c.first_name, c.phone_e164, c.sms_consent, c.opted_out_at "
        "FROM appointments a JOIN clients c ON c.id = a.client_id "
        "WHERE a.status = 'booked' AND a.reminder_sent_at IS NULL "
        "AND a.starts_at > ? AND a.starts_at <= ? ORDER BY a.starts_at",
        (to_db(now), to_db(now + lead)),
    ).fetchall()
    return [r for r in rows if can_receive_sms(r)]


def send_due_reminders(conn: sqlite3.Connection, provider: SmsProvider,
                       now: datetime | None = None, lead: timedelta = DEFAULT_LEAD) -> dict[str, int]:
    """Send every due reminder once. Safe to run every few minutes (cron / Task Scheduler)."""
    sent = failed = 0
    for appt in due_reminders(conn, now, lead):
        body = render_reminder(appt["first_name"], datetime.fromisoformat(appt["starts_at"]))
        result = provider.send(appt["phone_e164"], body)
        conn.execute(
            "INSERT INTO messages (client_id, direction, phone_e164, body, provider, provider_id, "
            "status, appointment_id, created_at) VALUES (?, 'out', ?, ?, ?, ?, ?, ?, ?)",
            (appt["client_id"], appt["phone_e164"], body, provider.name, result.provider_id,
             result.status if result.ok else f"failed: {result.error}", appt["id"], now_iso()),
        )
        if result.ok:
            conn.execute("UPDATE appointments SET reminder_sent_at = ? WHERE id = ?", (now_iso(), appt["id"]))
            sent += 1
        else:
            failed += 1
        conn.commit()
    return {"sent": sent, "failed": failed}


def day_summary(conn: sqlite3.Connection, day: str) -> dict:
    """Appointments on one date (YYYY-MM-DD) with counts per status."""
    rows = conn.execute(
        "SELECT a.*, c.first_name, c.phone_e164 FROM appointments a "
        "JOIN clients c ON c.id = a.client_id WHERE substr(a.starts_at, 1, 10) = ? ORDER BY a.starts_at",
        (day,),
    ).fetchall()
    counts = {s: 0 for s in ("booked", "confirmed", "cancelled", "attended", "no_show")}
    for r in rows:
        counts[r["status"]] += 1
    return {"day": day, "appointments": rows, "counts": counts,
            "reminded": sum(1 for r in rows if r["reminder_sent_at"])}


if __name__ == "__main__":  # python -m app.appointments  -> send due reminders once
    import logging

    from .config import get_settings
    from .db import connect
    from .providers import make_provider

    logging.basicConfig(level=logging.INFO)
    settings = get_settings()
    print(send_due_reminders(connect(settings.database_path), make_provider(settings)))
