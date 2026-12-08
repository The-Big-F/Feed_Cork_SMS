from datetime import datetime, timedelta

import pytest

from app.appointments import (InvalidDate, add_appointment, day_summary, due_reminders,
                              parse_local, render_reminder, send_due_reminders)
from app.importer import import_csv
from app.inbound import handle_inbound
from app.providers.base import SendResult
from app.providers.console import ConsoleProvider

NOW = datetime(2026, 12, 14, 11, 0)
APPT = datetime(2026, 12, 15, 10, 30)


@pytest.mark.parametrize("raw", ["15/12/2026 10:30", "2026-12-15T10:30", "2026-12-15 10:30", "15.12.2026 10:30"])
def test_parse_local(raw):
    assert parse_local(raw) == APPT


def test_parse_local_rejects_garbage():
    with pytest.raises(InvalidDate):
        parse_local("next tuesday")


def test_reminder_text_fits_one_sms():
    text = render_reminder("Aoife", APPT)
    assert "Tuesday 15 December" in text and "10:30" in text and "STOP" in text
    assert len(text) <= 160


@pytest.fixture
def booked(conn):
    import_csv(conn, "first_name,phone,sms_consent,next_appointment\n"
                     "Ann,0860000005,yes,15/12/2026 10:30\n"
                     "Bob,0860000006,yes,20/12/2026 10:30\n")
    return conn


def test_import_books_appointments(booked):
    assert booked.execute("SELECT COUNT(*) FROM appointments").fetchone()[0] == 2


def test_reimport_adds_new_appointment_to_existing_client(booked):
    report = import_csv(booked, "first_name,phone,sms_consent,next_appointment\n"
                                "Ann,0860000005,yes,22/12/2026 10:30\n")
    assert report.imported == 0 and report.appointments_added == 1


def test_only_appointments_within_24h_are_due(booked):
    due = due_reminders(booked, NOW)
    assert [r["first_name"] for r in due] == ["Ann"]


def test_reminder_sent_once(booked):
    provider = ConsoleProvider()
    assert send_due_reminders(booked, provider, NOW) == {"sent": 1, "failed": 0}
    assert send_due_reminders(booked, provider, NOW + timedelta(minutes=10)) == {"sent": 0, "failed": 0}
    assert len(provider.sent) == 1 and provider.sent[0][0] == "+353860000005"


def test_no_reminder_after_stop(booked):
    handle_inbound(booked, "+353860000005", "STOP", provider="test")
    assert due_reminders(booked, NOW) == []


def test_failed_send_is_retried_next_run(booked):
    class Broken:
        name = "broken"

        def send(self, to, body):
            return SendResult(ok=False, status="failed", error="network")

    assert send_due_reminders(booked, Broken(), NOW) == {"sent": 0, "failed": 1}
    assert len(due_reminders(booked, NOW)) == 1


def test_yes_confirms_and_no_cancels(booked, monkeypatch):
    monkeypatch.setattr("app.appointments.now_local", lambda: NOW)
    handle_inbound(booked, "+353860000005", "Yes thanks", provider="test")
    handle_inbound(booked, "+353860000006", "no sorry", provider="test")
    statuses = dict(booked.execute(
        "SELECT c.first_name, a.status FROM appointments a JOIN clients c ON c.id = a.client_id"))
    assert statuses == {"Ann": "confirmed", "Bob": "cancelled"}


def test_unclear_reply_needs_a_volunteer(booked, monkeypatch):
    monkeypatch.setattr("app.appointments.now_local", lambda: NOW)
    handle_inbound(booked, "+353860000005", "can I come Friday instead?", provider="test")
    msg = booked.execute("SELECT * FROM messages").fetchone()
    assert msg["handled_at"] is None
    handle_inbound(booked, "+353860000005", "YES", provider="test")
    msg = booked.execute("SELECT * FROM messages ORDER BY id DESC").fetchone()
    assert msg["handled_at"] is not None


def test_day_summary(booked):
    s = day_summary(booked, "2026-12-15")
    assert len(s["appointments"]) == 1 and s["counts"]["booked"] == 1


def test_duplicate_appointment_ignored(booked):
    cid = booked.execute("SELECT id FROM clients WHERE first_name='Ann'").fetchone()[0]
    assert add_appointment(booked, cid, APPT) is None
