from decimal import Decimal

import pytest

from src.normalizer.prices import detect_currency, parse_price


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("12,90 €", Decimal("12.90")),
        ("12.90", Decimal("12.90")),
        ("1 234,56 EUR", Decimal("1234.56")),
        ("1,234.56 USD", Decimal("1234.56")),
        (12, Decimal("12.00")),
        ("-3.00", None),
        ("unknown", None),
    ],
)
def test_parses_prices(raw, expected):
    assert parse_price(raw) == expected


def test_detects_currency_symbol():
    assert detect_currency("12,90 €") == "EUR"

