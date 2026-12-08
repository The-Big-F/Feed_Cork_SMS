"""Phone number normalisation to E.164 (+353...)."""
from __future__ import annotations

import phonenumbers
from phonenumbers import NumberParseException, PhoneNumberType

MOBILE_TYPES = {PhoneNumberType.MOBILE, PhoneNumberType.FIXED_LINE_OR_MOBILE}


class InvalidPhone(ValueError):
    pass


def to_e164(raw: str, region: str = "IE", *, require_mobile: bool = True) -> str:
    """Parse a human-typed number ("085 123 4567", "+353-85...") into E.164.

    Raises InvalidPhone if it isn't a valid number, or isn't a mobile when
    require_mobile is set (SMS to Irish landlines fails, Twilio error 21614).
    """
    raw = (raw or "").strip()
    if not raw:
        raise InvalidPhone("empty phone number")
    try:
        num = phonenumbers.parse(raw, region)
    except NumberParseException as exc:
        raise InvalidPhone(f"cannot parse {raw!r}: {exc}") from exc
    if not phonenumbers.is_valid_number(num):
        raise InvalidPhone(f"not a valid number: {raw!r}")
    if require_mobile and phonenumbers.number_type(num) not in MOBILE_TYPES:
        raise InvalidPhone(f"not a mobile number: {raw!r}")
    return phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.E164)


def mask(e164: str) -> str:
    """Show only the last 3 digits in the UI and logs: +353*******567."""
    if len(e164) <= 4:
        return e164
    return e164[:4] + "*" * (len(e164) - 7) + e164[-3:]
