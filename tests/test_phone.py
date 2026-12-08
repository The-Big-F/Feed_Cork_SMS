import pytest

from app.phone import InvalidPhone, mask, to_e164


@pytest.mark.parametrize("raw", ["085 000 0001", "0850000001", "+353 85 000 0001",
                                 "00353850000001", "085-000-0001", "(085) 000 0001"])
def test_irish_mobile_formats_normalise(raw):
    assert to_e164(raw) == "+353850000001"


def test_foreign_mobile_with_plus_is_kept():
    assert to_e164("+48 512 345 678") == "+48512345678"


@pytest.mark.parametrize("raw", ["", "not-a-number", "12345", "021 123 4567"])  # last is a Cork landline
def test_invalid_or_landline_rejected(raw):
    with pytest.raises(InvalidPhone):
        to_e164(raw)


def test_mask_hides_middle_digits():
    assert mask("+353850000123") == "+353******123"
