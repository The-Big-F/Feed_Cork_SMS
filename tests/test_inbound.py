import pytest

from app.db import can_receive_sms
from app.importer import import_csv
from app.inbound import Intent, classify, handle_inbound


@pytest.mark.parametrize("body,intent", [
    ("YES", Intent.YES), ("yes see you thursday", Intent.YES), ("Y", Intent.YES), ("Tá", Intent.YES),
    ("No", Intent.NO), ("can't make it", Intent.NO), ("Nie", Intent.NO),
    ("STOP", Intent.STOP), ("stop.", Intent.STOP), ("Unsubscribe", Intent.STOP),
    ("START", Intent.START),
    ("what time?", Intent.UNKNOWN), ("", Intent.UNKNOWN), ("👍", Intent.UNKNOWN),
])
def test_classify(body, intent):
    assert classify(body) is intent


@pytest.fixture
def ann(conn):
    import_csv(conn, "first_name,phone,sms_consent\nAnn,0860000005,yes\n")
    return conn


def _client(conn):
    return conn.execute("SELECT * FROM clients").fetchone()


def test_stop_opts_out_immediately(ann):
    assert handle_inbound(ann, "+353860000005", "STOP", provider="test") is Intent.STOP
    assert not can_receive_sms(_client(ann))


def test_start_opts_back_in(ann):
    handle_inbound(ann, "+353860000005", "stop", provider="test")
    handle_inbound(ann, "+353860000005", "start", provider="test")
    assert can_receive_sms(_client(ann))


def test_reply_logged_and_linked(ann):
    handle_inbound(ann, "086 000 0005", "Yes!", provider="test")
    msg = ann.execute("SELECT * FROM messages").fetchone()
    assert msg["direction"] == "in" and msg["intent"] == "yes"
    assert msg["client_id"] == _client(ann)["id"]


def test_unknown_sender_is_logged_without_client(conn):
    handle_inbound(conn, "+353850009999", "hello", provider="test")
    msg = conn.execute("SELECT * FROM messages").fetchone()
    assert msg["client_id"] is None
