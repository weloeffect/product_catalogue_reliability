"""Text helpers for matching and identifiers."""

from __future__ import annotations

import re
import unicodedata

import pandas as pd


def is_missing(value: object) -> bool:
    if value is None:
        return True
    try:
        if bool(pd.isna(value)):
            return True
    except (TypeError, ValueError):
        pass
    return not str(value).strip()


def clean_display_text(value: object) -> str:
    if is_missing(value):
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def comparison_key(value: object) -> str:
    text = clean_display_text(value).casefold()
    text = "".join(
        character
        for character in unicodedata.normalize("NFKD", text)
        if not unicodedata.combining(character)
    )
    return re.sub(r"[^a-z0-9]+", "", text)


def slugify(value: object) -> str:
    text = clean_display_text(value).casefold()
    text = "".join(
        character
        for character in unicodedata.normalize("NFKD", text)
        if not unicodedata.combining(character)
    )
    slug = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return slug or "product"

