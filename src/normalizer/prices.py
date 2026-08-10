"""Price and currency parsing."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
import re

from .text import clean_display_text, is_missing

CURRENCY_SYMBOLS = {"€": "EUR", "$": "USD", "£": "GBP", "¥": "JPY"}
VALID_CURRENCIES = {"EUR", "USD", "GBP", "JPY", "CHF", "CAD", "AUD"}


def detect_currency(value: object) -> str | None:
    text = clean_display_text(value).upper()
    for symbol, code in CURRENCY_SYMBOLS.items():
        if symbol in text:
            return code
    match = re.search(r"\b(EUR|USD|GBP|JPY|CHF|CAD|AUD)\b", text)
    return match.group(1) if match else None


def normalize_currency(value: object, fallback_value: object, default: str) -> str:
    if not is_missing(value):
        detected = detect_currency(value) or clean_display_text(value).upper()
        return detected
    return detect_currency(fallback_value) or default.upper()


def parse_price(value: object) -> Decimal | None:
    if is_missing(value):
        return None
    if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
        try:
            amount = Decimal(str(value))
            return amount.quantize(Decimal("0.01")) if amount >= 0 else None
        except InvalidOperation:
            return None

    text = clean_display_text(value)
    text = re.sub(r"[^0-9,.'\-\s]", "", text).replace("'", "").replace(" ", "")
    if not text or text == "-" or text.count("-") > 1 or ("-" in text and not text.startswith("-")):
        return None

    comma = text.rfind(",")
    dot = text.rfind(".")
    if comma >= 0 and dot >= 0:
        decimal_separator = "," if comma > dot else "."
        thousands_separator = "." if decimal_separator == "," else ","
        text = text.replace(thousands_separator, "").replace(decimal_separator, ".")
    elif comma >= 0 or dot >= 0:
        separator = "," if comma >= 0 else "."
        parts = text.split(separator)
        if len(parts) > 2 or (len(parts) == 2 and len(parts[1]) == 3 and len(parts[0]) >= 1):
            text = "".join(parts)
        else:
            text = ".".join(parts)
    try:
        amount = Decimal(text)
    except InvalidOperation:
        return None
    return amount.quantize(Decimal("0.01")) if amount >= 0 else None

