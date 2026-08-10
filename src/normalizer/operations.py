"""Safe deterministic execution of approved catalogue plans."""

from __future__ import annotations

import re
from typing import Any

import pandas as pd

from .models import AgentOperation, AgentPlan, NormalizationResult, OperationType
from .pipeline import REPORT_COLUMNS, normalize_catalogue
from .prices import parse_price
from .text import clean_display_text, comparison_key

SIZE_PATTERN = re.compile(r"(?<!\w)(\d+(?:[.,]\d+)?)\s*(ml|cl|l|g|kg)(?!\w)", re.IGNORECASE)


class OperationExecutionError(ValueError):
    """Raised when an approved plan cannot be executed safely."""


def normalize_size(value: object) -> str:
    text = clean_display_text(value).lower().replace(",", ".")
    match = SIZE_PATTERN.search(text)
    if not match:
        return clean_display_text(value)
    amount = float(match.group(1))
    rendered = str(int(amount)) if amount.is_integer() else str(amount).rstrip("0").rstrip(".")
    return f"{rendered} {match.group(2).lower()}"


def _audit(context: dict[str, str], operation: AgentOperation, source_row: int, issue_type: str,
           field: str, before: object, after: object, severity: str = "info",
           status: str = "automatic") -> dict[str, Any]:
    return {
        **context, "operation_id": operation.operation_id, "operation_type": operation.operation_type.value,
        "source_row": source_row, "issue_type": issue_type, "field": field,
        "original_value": "" if pd.isna(before) else str(before),
        "normalized_value": "" if pd.isna(after) else str(after), "severity": severity,
        "resolution_status": status, "change_origin": "automatic",
    }


def _operation_for_field(plan: AgentPlan, field: str) -> AgentOperation:
    preferred = {
        "name": OperationType.NORMALIZE_TEXT, "price": OperationType.NORMALIZE_PRICE,
        "currency": OperationType.NORMALIZE_CURRENCY, "category": OperationType.NORMALIZE_CATEGORY,
        "size": OperationType.NORMALIZE_SIZE,
    }.get(field)
    return next((op for op in plan.operations if op.operation_type is preferred), plan.operations[0])


def _tag_base_report(report: pd.DataFrame, plan: AgentPlan, context: dict[str, str]) -> pd.DataFrame:
    tagged = report.reindex(columns=REPORT_COLUMNS).copy()
    for index, row in tagged.iterrows():
        operation = _operation_for_field(plan, str(row.get("field", "")))
        for key, value in context.items():
            tagged.at[index, key] = value
        tagged.at[index, "operation_id"] = operation.operation_id
        tagged.at[index, "operation_type"] = operation.operation_type.value
        tagged.at[index, "change_origin"] = "automatic"
    return tagged


def _extract_sizes(catalogue: pd.DataFrame, operation: AgentOperation, report: list[dict[str, Any]],
                   context: dict[str, str]) -> None:
    source_field = operation.parameters.get("source_field", "name")
    if source_field not in catalogue.columns:
        raise OperationExecutionError(f"extract_size source field is unavailable: {source_field}")
    for index, row in catalogue.iterrows():
        if clean_display_text(row.get("size")):
            continue
        match = SIZE_PATTERN.search(clean_display_text(row.get(source_field)))
        if match:
            size = normalize_size(match.group(0))
            catalogue.at[index, "size"] = size
            report.append(_audit(context, operation, int(row["source_row"]), "size_extracted", "size", "", size))


def _detect_duplicates(catalogue: pd.DataFrame, operation: AgentOperation,
                       report: list[dict[str, Any]], context: dict[str, str]) -> None:
    fields = operation.parameters.get("fields", ["name", "category", "size"])
    seen: dict[tuple[str, ...], int] = {}
    for index, row in catalogue.iterrows():
        key = tuple(comparison_key(row.get(field)) for field in fields)
        if not key[0]:
            continue
        if key in seen:
            source_row = int(row["source_row"])
            previous = seen[key]
            catalogue.at[index, "include"] = False
            message = f"Duplicate of source row {previous}"
            existing = clean_display_text(catalogue.at[index, "issues"])
            catalogue.at[index, "issues"] = "; ".join(filter(None, [existing, message]))
            report.append(_audit(context, operation, source_row, "duplicate", "row", source_row,
                                 previous, "warning", "excluded_by_default"))
        else:
            seen[key] = int(row["source_row"])


def execute_agent_plan(source: pd.DataFrame, plan: AgentPlan, session_id: str,
                       instruction: str, default_currency: str = "EUR") -> NormalizationResult:
    """Execute an already human-approved plan using only the operation allowlist."""
    if not plan.operations or plan.operations[0].operation_type is not OperationType.MAP_COLUMNS:
        raise OperationExecutionError("The approved plan does not begin with column mapping.")
    mapping = plan.operations[0].parameters["mapping"]
    required_missing = [field for field in ("name", "price", "category") if not mapping.get(field)]
    if required_missing:
        raise OperationExecutionError("Resolve required column mappings before execution: " + ", ".join(required_missing))
    context = {"session_id": session_id, "instruction": instruction, "plan_version": plan.plan_version}
    result = normalize_catalogue(source.copy(deep=True), mapping, default_currency, detect_duplicates=False)
    report = _tag_base_report(result.report, plan, context).to_dict(orient="records")
    catalogue = result.catalogue.copy(deep=True)

    for operation in plan.operations[1:]:
        kind = operation.operation_type
        if kind in {OperationType.NORMALIZE_TEXT, OperationType.NORMALIZE_PRICE,
                    OperationType.NORMALIZE_CURRENCY, OperationType.NORMALIZE_CATEGORY}:
            continue  # Baseline normalization applies these deterministic parsers and is already audited.
        if kind is OperationType.NORMALIZE_SIZE:
            for index, row in catalogue.iterrows():
                before = row.get("size")
                after = normalize_size(before)
                if clean_display_text(before) != after:
                    catalogue.at[index, "size"] = after
                    report.append(_audit(context, operation, int(row["source_row"]), "normalized_value", "size", before, after))
        elif kind is OperationType.EXTRACT_SIZE:
            _extract_sizes(catalogue, operation, report, context)
        elif kind is OperationType.DETECT_DUPLICATES:
            _detect_duplicates(catalogue, operation, report, context)
        elif kind is OperationType.EXCLUDE_INVALID_PRICE:
            for index, row in catalogue.iterrows():
                if parse_price(row.get("price")) is None and bool(row.get("include", True)):
                    catalogue.at[index, "include"] = False
                    report.append(_audit(context, operation, int(row["source_row"]), "invalid_price_excluded",
                                         "row", "included", "excluded", "warning", "excluded_by_agent"))
        elif kind is OperationType.SORT_ROWS:
            field = operation.parameters["field"]
            ascending = operation.parameters["direction"] == "asc"
            before_positions = {int(row.source_row): pos for pos, row in enumerate(catalogue.itertuples())}
            catalogue = catalogue.sort_values(field, ascending=ascending, na_position="last", kind="stable").reset_index(drop=True)
            for position, row in enumerate(catalogue.itertuples()):
                old_position = before_positions[int(row.source_row)]
                if old_position != position:
                    report.append(_audit(context, operation, int(row.source_row), "row_reordered", "row_order",
                                         old_position + 1, position + 1))
        else:
            raise OperationExecutionError(f"Unsupported operation at execution time: {kind.value}")
    return NormalizationResult(catalogue, pd.DataFrame(report, columns=REPORT_COLUMNS))
