"""Settings read from environment variables (or a .env file)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _load_dotenv(path: Path = Path(".env")) -> None:
    """Tiny .env loader so we don't need python-dotenv. Existing env vars win."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


@dataclass(frozen=True)
class Settings:
    sms_provider: str
    database_path: str
    default_region: str
    twilio_account_sid: str
    twilio_auth_token: str
    twilio_from_number: str
    android_gateway_url: str = ""
    android_gateway_username: str = ""
    android_gateway_password: str = ""
    android_gateway_signing_key: str = ""


def get_settings() -> Settings:
    _load_dotenv()
    return Settings(
        sms_provider=os.getenv("SMS_PROVIDER", "console").lower(),
        database_path=os.getenv("DATABASE_PATH", "data/feedcork.db"),
        default_region=os.getenv("DEFAULT_REGION", "IE"),
        twilio_account_sid=os.getenv("TWILIO_ACCOUNT_SID", ""),
        twilio_auth_token=os.getenv("TWILIO_AUTH_TOKEN", ""),
        twilio_from_number=os.getenv("TWILIO_FROM_NUMBER", ""),
        android_gateway_url=os.getenv("ANDROID_GATEWAY_URL", ""),
        android_gateway_username=os.getenv("ANDROID_GATEWAY_USERNAME", ""),
        android_gateway_password=os.getenv("ANDROID_GATEWAY_PASSWORD", ""),
        android_gateway_signing_key=os.getenv("ANDROID_GATEWAY_SIGNING_KEY", ""),
    )
