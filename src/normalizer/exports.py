"""Export helpers for normalized catalogues and audit reports."""

from __future__ import annotations

import json

import pandas as pd

from .pipeline import OUTPUT_COLUMNS, REPORT_COLUMNS


def add_approval_record(report: pd.DataFrame, context: dict[str, str], stage: str) -> pd.DataFrame:
    """Append an auditable human approval event."""
    entry = {
        "session_id": context.get("session_id", ""), "instruction": context.get("instruction", ""),
        "plan_version": context.get("plan_version", ""), "operation_id": stage,
        "operation_type": "approval", "source_row": 0, "issue_type": f"{stage}_approved",
        "field": "workflow", "original_value": "pending", "normalized_value": "approved",
        "severity": "info", "resolution_status": "user_approved", "change_origin": "approved",
    }
    return pd.concat([report.reindex(columns=REPORT_COLUMNS), pd.DataFrame([entry], columns=REPORT_COLUMNS)], ignore_index=True)


def build_final_report(original: pd.DataFrame, reviewed: pd.DataFrame,
                       base_report: pd.DataFrame, context: dict[str, str] | None = None) -> pd.DataFrame:
    """Combine automatic findings with the user's review decisions."""
    context = context or {}
    entries = base_report.reindex(columns=REPORT_COLUMNS).to_dict(orient="records")
    original_by_row = original.set_index("source_row", drop=False)

    for _, reviewed_row in reviewed.iterrows():
        source_row = int(reviewed_row["source_row"])
        if source_row not in original_by_row.index:
            continue
        original_row = original_by_row.loc[source_row]
        if not bool(reviewed_row.get("include", False)):
            entries.append({
                "session_id": context.get("session_id", ""),
                "instruction": context.get("instruction", ""),
                "plan_version": context.get("plan_version", ""),
                "operation_id": "review",
                "operation_type": "exclude_row",
                "source_row": source_row,
                "issue_type": "row_excluded",
                "field": "row",
                "original_value": "included" if bool(original_row.get("include", True)) else "excluded_by_default",
                "normalized_value": "excluded",
                "severity": "warning",
                "resolution_status": "user_excluded",
                "change_origin": "user_excluded",
            })
        for field in OUTPUT_COLUMNS:
            before = original_row.get(field)
            after = reviewed_row.get(field)
            before_text = "" if pd.isna(before) else str(before)
            after_text = "" if pd.isna(after) else str(after)
            if before_text != after_text:
                entries.append({
                    "session_id": context.get("session_id", ""),
                    "instruction": context.get("instruction", ""),
                    "plan_version": context.get("plan_version", ""),
                    "operation_id": "review",
                    "operation_type": "user_correction",
                    "source_row": source_row,
                    "issue_type": "user_correction",
                    "field": field,
                    "original_value": before_text,
                    "normalized_value": after_text,
                    "severity": "info",
                    "resolution_status": "user_corrected",
                    "change_origin": "user_corrected",
                })
    return pd.DataFrame(entries, columns=REPORT_COLUMNS)


def _included(catalogue: pd.DataFrame) -> pd.DataFrame:
    result = catalogue.loc[catalogue["include"].fillna(False), OUTPUT_COLUMNS].copy()
    result["price"] = pd.to_numeric(result["price"], errors="coerce").round(2)
    return result


def catalogue_to_csv(catalogue: pd.DataFrame) -> bytes:
    return _included(catalogue).to_csv(index=False).encode("utf-8-sig")


def catalogue_to_json(catalogue: pd.DataFrame) -> bytes:
    records = _included(catalogue).to_dict(orient="records")
    return json.dumps(records, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")


def report_to_csv(report: pd.DataFrame) -> bytes:
    safe_report = report.reindex(columns=REPORT_COLUMNS)
    return safe_report.to_csv(index=False).encode("utf-8-sig")
