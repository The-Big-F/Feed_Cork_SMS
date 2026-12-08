"""Import clients from a CSV export (e.g. a spreadsheet the team already keeps).

Rules:
* Only `first_name`, `phone` and `sms_consent` are read. Every other column is
  ignored and reported, so staff can see we did not take it.
* Rows without explicit consent are NOT stored at all (data minimisation).
* Numbers are normalised to E.164; invalid or landline numbers are rejected.
* Optional `next_appointment` column (e.g. "15/12/2026 10:30", Irish time)
  books an appointment. Re-importing next week's sheet adds new appointments
  to existing clients.
* Duplicates (same E.164) are not created twice; existing opt-outs are never
  undone by an import.
"""
from __future__ import annotations

import csv
import io
import sqlite3
from dataclasses import dataclass, field

from .appointments import InvalidDate, add_appointment, parse_local
from .db import now_iso
from .phone import InvalidPhone, to_e164

REQUIRED = {"first_name", "phone", "sms_consent"}
OPTIONAL = {"next_appointment"}
CONSENT_YES = {"yes", "y", "true", "1", "x"}

# Header aliases a volunteer's spreadsheet might use.
ALIASES = {
    "name": "first_name",
    "firstname": "first_name",
    "first name": "first_name",
    "mobile": "phone",
    "phone number": "phone",
    "mobile number": "phone",
    "consent": "sms_consent",
    "sms consent": "sms_consent",
    "sms_ok": "sms_consent",
    "appointment": "next_appointment",
    "next appointment": "next_appointment",
    "appointment date": "next_appointment",
}


@dataclass
class ImportReport:
    imported: int = 0
    skipped_no_consent: int = 0
    skipped_duplicate: int = 0
    appointments_added: int = 0
    errors: list[str] = field(default_factory=list)
    ignored_columns: list[str] = field(default_factory=list)


def _norm_header(h: str) -> str:
    key = (h or "").strip().lower()
    return ALIASES.get(key, key)


def import_csv(conn: sqlite3.Connection, text: str, *, region: str = "IE",
               source: str = "csv-import") -> ImportReport:
    report = ImportReport()
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    if reader.fieldnames is None:
        report.errors.append("file is empty")
        return report

    header_map = {h: _norm_header(h) for h in reader.fieldnames}
    present = set(header_map.values())
    missing = REQUIRED - present
    if missing:
        report.errors.append(f"missing column(s): {', '.join(sorted(missing))}")
        return report
    report.ignored_columns = [h for h, n in header_map.items() if n not in REQUIRED | OPTIONAL]

    seen: set[str] = set()
    for line_no, raw in enumerate(reader, start=2):  # line 1 is the header
        row = {header_map[k]: (v or "").strip() for k, v in raw.items() if k in header_map}
        if row.get("sms_consent", "").lower() not in CONSENT_YES:
            report.skipped_no_consent += 1
            continue
        name = row.get("first_name", "")
        if not name:
            report.errors.append(f"line {line_no}: missing first name")
            continue
        try:
            phone = to_e164(row.get("phone", ""), region)
        except InvalidPhone as exc:
            report.errors.append(f"line {line_no}: {exc}")
            continue
        appt_raw = row.get("next_appointment", "")
        starts_at = None
        if appt_raw:
            try:
                starts_at = parse_local(appt_raw)
            except InvalidDate as exc:
                report.errors.append(f"line {line_no}: {exc}")
                continue

        if phone in seen:
            report.skipped_duplicate += 1
        else:
            seen.add(phone)
            cur = conn.execute(
                "INSERT OR IGNORE INTO clients "
                "(first_name, phone_e164, sms_consent, consent_at, consent_source, created_at) "
                "VALUES (?, ?, 1, ?, ?, ?)",
                (name, phone, now_iso(), source, now_iso()),
            )
            if cur.rowcount:
                report.imported += 1
            else:
                report.skipped_duplicate += 1

        if starts_at is not None:
            client_id = conn.execute("SELECT id FROM clients WHERE phone_e164 = ?", (phone,)).fetchone()[0]
            if add_appointment(conn, client_id, starts_at):
                report.appointments_added += 1
    conn.commit()
    return report
