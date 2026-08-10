"""Core catalogue normalization and validation pipeline."""

from __future__ import annotations

from collections import defaultdict

import pandas as pd

from .models import NormalizationResult
from .prices import VALID_CURRENCIES, normalize_currency, parse_price
from .text import clean_display_text, comparison_key, slugify

OUTPUT_COLUMNS = ["product_id", "name", "price", "currency", "category", "size"]
REVIEW_COLUMNS = ["include", "source_row", *OUTPUT_COLUMNS, "issues"]
REPORT_COLUMNS = [
    "session_id", "instruction", "plan_version", "operation_id", "operation_type",
    "source_row", "issue_type", "field", "original_value", "normalized_value",
    "severity", "resolution_status", "change_origin",
]


def _issue(source_row: int, kind: str, field: str, original: object, normalized: object,
           severity: str = "warning", status: str = "automatic") -> dict[str, object]:
    return {
        "session_id": "", "instruction": "", "plan_version": "",
        "operation_id": "", "operation_type": "normalization",
        "source_row": source_row,
        "issue_type": kind,
        "field": field,
        "original_value": "" if pd.isna(original) else str(original),
        "normalized_value": "" if normalized is None else str(normalized),
        "severity": severity,
        "resolution_status": status,
        "change_origin": "automatic",
    }


def normalize_catalogue(source: pd.DataFrame, mapping: dict[str, str | None],
                        default_currency: str = "EUR", detect_duplicates: bool = True) -> NormalizationResult:
    rows: list[dict[str, object]] = []
    report: list[dict[str, object]] = []
    slug_counts: defaultdict[str, int] = defaultdict(int)
    seen_duplicates: dict[tuple[str, str], int] = {}

    for index, source_record in source.iterrows():
        source_row = index + 2
        original_name = source_record.get(mapping.get("name")) if mapping.get("name") else None
        original_price = source_record.get(mapping.get("price")) if mapping.get("price") else None
        original_currency = source_record.get(mapping.get("currency")) if mapping.get("currency") else None
        original_category = source_record.get(mapping.get("category")) if mapping.get("category") else None
        original_size = source_record.get(mapping.get("size")) if mapping.get("size") else None

        name = clean_display_text(original_name)
        category = clean_display_text(original_category)
        size = clean_display_text(original_size)
        amount = parse_price(original_price)
        currency = normalize_currency(original_currency, original_price, default_currency)
        row_issues: list[str] = []

        for field, original, normalized in (
            ("name", original_name, name), ("price", original_price, amount),
            ("currency", original_currency, currency), ("category", original_category, category),
            ("size", original_size, size),
        ):
            if field in {"name", "price", "category"} and (normalized is None or normalized == ""):
                row_issues.append(f"Missing or invalid {field}")
                report.append(_issue(source_row, "invalid_required_field", field, original, normalized,
                                     "error", "needs_review"))
            elif field == "currency" and currency not in VALID_CURRENCIES:
                row_issues.append("Invalid currency")
                report.append(_issue(source_row, "invalid_currency", field, original, currency,
                                     "error", "needs_review"))
            elif str(original if original is not None else "").strip() != str(normalized):
                issue_type = "default_applied" if field == "currency" and not clean_display_text(original) else "normalized_value"
                report.append(_issue(source_row, issue_type, field, original, normalized))

        slug = slugify(name)
        slug_counts[slug] += 1
        product_id = f"{slug}-{slug_counts[slug]:03d}"

        duplicate_key = (comparison_key(name), comparison_key(category))
        include = True
        if detect_duplicates and all(duplicate_key):
            if duplicate_key in seen_duplicates:
                include = False
                row_issues.append(f"Duplicate of source row {seen_duplicates[duplicate_key]}")
                report.append(_issue(source_row, "duplicate", "row", source_row,
                                     seen_duplicates[duplicate_key], "warning", "excluded_by_default"))
            else:
                seen_duplicates[duplicate_key] = source_row

        rows.append({
            "include": include,
            "source_row": source_row,
            "product_id": product_id,
            "name": name,
            "price": float(amount) if amount is not None else None,
            "currency": currency,
            "category": category,
            "size": size,
            "issues": "; ".join(row_issues),
        })

    catalogue = pd.DataFrame(rows, columns=REVIEW_COLUMNS)
    return NormalizationResult(catalogue, pd.DataFrame(report, columns=REPORT_COLUMNS))


def revalidate_catalogue(catalogue: pd.DataFrame) -> pd.DataFrame:
    """Validate user-edited review rows and refresh issue messages."""
    result = catalogue.copy()
    seen_ids: set[str] = set()
    for index, row in result.iterrows():
        issues: list[str] = []
        if not clean_display_text(row.get("name")):
            issues.append("Missing name")
        if parse_price(row.get("price")) is None:
            issues.append("Missing or invalid price")
        currency = clean_display_text(row.get("currency")).upper()
        if currency not in VALID_CURRENCIES:
            issues.append("Invalid currency")
        if not clean_display_text(row.get("category")):
            issues.append("Missing category")
        product_id = clean_display_text(row.get("product_id"))
        if not product_id:
            issues.append("Missing product ID")
        elif product_id in seen_ids:
            issues.append("Duplicate product ID")
        seen_ids.add(product_id)
        result.at[index, "issues"] = "; ".join(issues)
    return result
