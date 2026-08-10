"""Schema and deterministic field validators."""

from __future__ import annotations

import re
from urllib.parse import urlparse

import pandas as pd

from .config import PipelineConfig
from .normalization import is_null, normalize_text, normalize_vat


class SchemaError(ValueError):
    """Raised when a catalogue cannot safely enter row processing."""


def validate_schema(frame: pd.DataFrame, config: PipelineConfig) -> list[str]:
    duplicate_headers = frame.columns[frame.columns.duplicated()].tolist()
    if duplicate_headers:
        raise SchemaError(f"Duplicate headers: {', '.join(map(str, duplicate_headers))}")
    missing = [column for column in config.required_columns if column not in frame.columns]
    if missing:
        raise SchemaError(f"Missing required columns: {', '.join(missing)}")
    return [f"Entirely empty column: {column}" for column in frame.columns if frame[column].isna().all()]


def ean_status(value: object) -> tuple[bool, str | None]:
    if is_null(value):
        return False, "MISSING_EAN"
    digits = re.sub(r"\.0$", "", str(value).strip())
    if not digits.isdigit() or len(digits) not in {8, 13}:
        return False, "INVALID_EAN_LENGTH"
    expected = int(digits[-1])
    body = list(map(int, reversed(digits[:-1])))
    calculated = (10 - sum(number * (3 if index % 2 == 0 else 1) for index, number in enumerate(body)) % 10) % 10
    return (True, None) if expected == calculated else (False, "INVALID_EAN_CHECKSUM")


def image_url_status(value: object) -> tuple[bool, str | None]:
    if is_null(value):
        return False, "INVALID_IMAGE_URL"
    parsed = urlparse(str(value).strip())
    valid = parsed.scheme in {"http", "https"} and bool(parsed.netloc)
    return (True, None) if valid else (False, "INVALID_IMAGE_URL")


def taxonomy_status(value: object, config: PipelineConfig) -> tuple[bool, str | None]:
    normalized = normalize_text(value)
    if not normalized:
        return False, "MISSING_TAXONOMY"
    levels = [part.strip() for part in normalized.split(config.taxonomy_separator)]
    if len(levels) > config.maximum_taxonomy_levels:
        return False, "TOO_MANY_TAXONOMY_LEVELS"
    if any(not level for level in levels):
        return False, "INVALID_TAXONOMY_PATH"
    if config.taxonomy_paths:
        allowed = {normalize_text(path) for path in config.taxonomy_paths}
        current = ""
        for level in levels:
            current = f"{current} > {level}" if current else level
            if current not in allowed:
                return False, "UNKNOWN_TAXONOMY"
    return True, None


def vat_status(value: object, config: PipelineConfig) -> tuple[bool, float | None, str | None]:
    if is_null(value):
        return False, None, "MISSING_VAT"
    normalized = normalize_vat(value)
    if normalized is None:
        return False, None, "INVALID_VAT_FORMAT"
    if normalized not in config.allowed_vat_rates:
        return False, normalized, "UNKNOWN_VAT_RATE"
    return True, normalized, None
