from pathlib import Path

from app.importer import import_csv

SAMPLE = Path(__file__).parent.parent / "sample_data" / "clients_sample.csv"


def test_sample_file(conn):
    report = import_csv(conn, SAMPLE.read_text(encoding="utf-8"))
    assert report.imported == 3          # Aoife, Seán, Piotr
    assert report.skipped_no_consent == 1  # Mary
    assert report.skipped_duplicate == 1   # Aoife (dup)
    assert len(report.errors) == 1 and "line 5" in report.errors[0]  # Tom
    assert report.ignored_columns == ["address", "notes"]


def test_extra_columns_never_reach_the_database(conn):
    import_csv(conn, SAMPLE.read_text(encoding="utf-8"))
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(clients)")}
    assert "address" not in cols and "notes" not in cols
    dump = "\n".join(conn.iterdump())
    assert "Example St" not in dump and "nuts" not in dump


def test_no_consent_rows_not_stored(conn):
    import_csv(conn, SAMPLE.read_text(encoding="utf-8"))
    names = {r["first_name"] for r in conn.execute("SELECT first_name FROM clients")}
    assert "Mary" not in names


def test_header_aliases_and_bom(conn):
    text = "﻿Name,Mobile Number,Consent\nAnn,086 000 0005,Yes\n"
    report = import_csv(conn, text)
    assert report.imported == 1


def test_missing_column_reported(conn):
    report = import_csv(conn, "first_name,phone\nAnn,0860000005\n")
    assert report.imported == 0
    assert "sms_consent" in report.errors[0]


def test_reimport_does_not_undo_opt_out(conn):
    text = "first_name,phone,sms_consent\nAnn,0860000005,yes\n"
    import_csv(conn, text)
    conn.execute("UPDATE clients SET opted_out_at = '2026-12-01T00:00:00+00:00'")
    report = import_csv(conn, text)
    assert report.imported == 0
    row = conn.execute("SELECT opted_out_at FROM clients").fetchone()
    assert row["opted_out_at"] is not None
