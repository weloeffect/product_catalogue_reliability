"""Deterministic, non-semantic catalogue normalization."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

import pandas as pd


def is_null(value: Any, null_tokens: tuple[str, ...] = ("", "null", "n/a", "na", "-")) -> bool:
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return True
    return str(value).strip().casefold() in null_tokens


def normalize_text(value: Any) -> str | None:
    if is_null(value):
        return None
    text = unicodedata.normalize("NFKC", str(value))
    text = text.replace("’", "'").replace("`", "'")
    return re.sub(r"\s+", " ", text).strip()


def comparison_key(value: Any) -> str:
    text = normalize_text(value) or ""
    text = "".join(
        char for char in unicodedata.normalize("NFKD", text.casefold())
        if not unicodedata.combining(char)
    )
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def normalize_vat(value: Any) -> float | None:
    if is_null(value):
        return None
    cleaned = str(value).strip().replace("%", "").replace(",", ".").strip()
    try:
        return float(cleaned)
    except ValueError:
        return None


_UNIT_PATTERN = re.compile(r"(?i)\b(\d+(?:[.,]\d+)?)\s*(ml|cl|l|gr|g|kg)\b")


def normalize_units_in_name(value: Any) -> str | None:
    text = normalize_text(value)
    if text is None:
        return None

    def replace(match: re.Match[str]) -> str:
        amount = float(match.group(1).replace(",", "."))
        unit = match.group(2).lower()
        if unit == "ml" and amount >= 1000:
            amount, unit = amount / 1000, "L"
        elif unit == "cl" and amount >= 100:
            amount, unit = amount / 100, "L"
        elif unit in {"gr", "g"}:
            unit = "g"
        elif unit == "kg":
            unit = "kg"
        else:
            unit = "L" if unit == "l" else unit
        formatted = str(int(amount)) if amount.is_integer() else f"{amount:g}"
        return f"{formatted} {unit}"

    return _UNIT_PATTERN.sub(replace, text)


def extract_quantity(value: Any) -> tuple[float | None, str | None]:
    text = normalize_units_in_name(value) or ""
    matches = list(_UNIT_PATTERN.finditer(text))
    if not matches:
        normalized = re.search(r"(?i)\b(\d+(?:[.,]\d+)?)\s+(L|g|kg)\b", text)
        if not normalized:
            return None, None
        return float(normalized.group(1).replace(",", ".")), normalized.group(2)
    match = matches[-1]
    return float(match.group(1).replace(",", ".")), match.group(2)
