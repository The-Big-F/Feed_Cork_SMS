import os

import pytest

os.environ.setdefault("DATABASE_PATH", ":memory:")
os.environ.setdefault("SMS_PROVIDER", "console")

from app.config import Settings  # noqa: E402
from app.db import connect  # noqa: E402


@pytest.fixture
def conn():
    c = connect(":memory:")
    yield c
    c.close()


@pytest.fixture
def settings():
    return Settings(sms_provider="console", database_path=":memory:", default_region="IE",
                    twilio_account_sid="", twilio_auth_token="", twilio_from_number="")
