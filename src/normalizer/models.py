"""Shared data structures used by the normalization pipeline."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any

import pandas as pd


@dataclass(frozen=True)
class ColumnSuggestion:
    source_column: str | None
    confidence: float


@dataclass
class NormalizationResult:
    catalogue: pd.DataFrame
    report: pd.DataFrame


class OperationType(str, Enum):
    MAP_COLUMNS = "map_columns"
    NORMALIZE_TEXT = "normalize_text"
    NORMALIZE_PRICE = "normalize_price"
    NORMALIZE_CURRENCY = "normalize_currency"
    NORMALIZE_CATEGORY = "normalize_category"
    NORMALIZE_SIZE = "normalize_size"
    EXTRACT_SIZE = "extract_size"
    DETECT_DUPLICATES = "detect_duplicates"
    EXCLUDE_INVALID_PRICE = "exclude_invalid_price"
    SORT_ROWS = "sort_rows"


@dataclass(frozen=True)
class AgentOperation:
    operation_id: str
    operation_type: OperationType
    target_fields: tuple[str, ...]
    parameters: dict[str, Any]
    explanation: str
    source_instruction_ref: str


@dataclass(frozen=True)
class AgentPlan:
    interpreted_instruction: str
    operations: tuple[AgentOperation, ...]
    fields_affected: tuple[str, ...]
    potentially_excluded_rows: str
    confidence: float
    warnings: tuple[str, ...]
    unsupported_requests: tuple[str, ...]
    plan_version: str = "1.0"
