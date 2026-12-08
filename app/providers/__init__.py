"""SMS providers behind one small interface, so Feed Cork can switch between
Twilio, an Android phone gateway, or a cheaper aggregator without touching the
rest of the app."""
from __future__ import annotations

from ..config import Settings
from .android_gateway import AndroidGatewayProvider
from .base import SendResult, SmsProvider
from .console import ConsoleProvider
from .twilio import TwilioProvider

__all__ = ["AndroidGatewayProvider", "SendResult", "SmsProvider", "ConsoleProvider", "TwilioProvider", "make_provider"]


def make_provider(settings: Settings) -> SmsProvider:
    if settings.sms_provider == "twilio":
        return TwilioProvider(
            settings.twilio_account_sid,
            settings.twilio_auth_token,
            settings.twilio_from_number,
        )
    if settings.sms_provider == "android":
        return AndroidGatewayProvider(
            settings.android_gateway_url,
            settings.android_gateway_username,
            settings.android_gateway_password,
        )
    if settings.sms_provider == "console":
        return ConsoleProvider()
    raise ValueError(f"unknown SMS_PROVIDER: {settings.sms_provider!r}")
