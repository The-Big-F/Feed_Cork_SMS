"""SQLite storage. Plain sqlite3 keeps the project dependency-light.

Data minimisation (GDPR art. 5(1)(c)): we store only what is needed to send a
reminder and record a reply: a first name for personalisation, the phone number,
and the consent record. No addresses, notes, household or health data.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS clients (
    id              INTEGER PRIMARY KEY,
    first_name      TEXT NOT NULL,
    phone_e164      TEXT NOT NULL UNIQUE,
    sms_consent     INTEGER NOT NULL DEFAULT 0,
    consent_at      TEXT,
    consent_source  TEXT,
    opted_out_at    TEXT,
    created_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id              INTEGER PRIMARY KEY,
    client_id       INTEGER REFERENCES clients(id) ON DELETE SET NULL,
    direction       TEXT NOT NULL CHECK (direction IN ('out', 'in')),
    phone_e164      TEXT NOT NULL,
    body            TEXT NOT NULL,
    provider        TEXT NOT NULL,
    provider_id     TEXT,
    status          TEXT NOT NULL,
    intent          TEXT,
    appointment_id  INTEGER REFERENCES appointments(id) ON DELETE SET NULL,
    handled_at      TEXT,
    created_at      TEXT NOT NULL
);

-- starts_at is local Irish time (Europe/Dublin), "YYYY-MM-DDTHH:MM".
CREATE TABLE IF NOT EXISTS appointments (
    id                INTEGER PRIMARY KEY,
    client_id         INTEGER NOT NULL REFERENCES clients(id) ON DELETE CASCADE,
    starts_at         TEXT NOT NULL,
    status            TEXT NOT NULL DEFAULT 'booked'
                      CHECK (status IN ('booked', 'confirmed', 'cancelled', 'attended', 'no_show')),
    reminder_sent_at  TEXT,
    created_at        TEXT NOT NULL,
    UNIQUE (client_id, starts_at)
);
CREATE INDEX IF NOT EXISTS idx_appointments_starts ON appointments (starts_at);
"""

APPOINTMENT_STATUSES = ("booked", "confirmed", "cancelled", "attended", "no_show")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(path: str) -> sqlite3.Connection:
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    _migrate(conn)
    return conn


def _migrate(conn: sqlite3.Connection) -> None:
    """Add columns introduced after the first version to existing databases."""
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(messages)")}
    for name, ddl in (("appointment_id", "INTEGER"), ("handled_at", "TEXT")):
        if name not in cols:
            conn.execute(f"ALTER TABLE messages ADD COLUMN {name} {ddl}")
    conn.commit()


def can_receive_sms(row: sqlite3.Row) -> bool:
    return bool(row["sms_consent"]) and row["opted_out_at"] is None
