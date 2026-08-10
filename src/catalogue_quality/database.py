"""SQLite persistence for reviewed mappings and audit events."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any


class CatalogueDatabase:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize(self) -> None:
        with self.connect() as connection:
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS validated_product_mapping (
                    lookup_key TEXT PRIMARY KEY, ean TEXT, raw_name TEXT,
                    normalized_name TEXT NOT NULL, taxonomy TEXT,
                    validation_source TEXT NOT NULL, validated_at TEXT DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS review_decision (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, product_id TEXT NOT NULL,
                    decision TEXT NOT NULL, original_json TEXT NOT NULL,
                    result_json TEXT NOT NULL, reviewer TEXT NOT NULL,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                );
            """)

    def find_mapping(self, ean: object, normalized_name: str | None) -> dict[str, Any] | None:
        keys = []
        if ean and str(ean).strip():
            keys.append(f"ean:{str(ean).strip()}")
        if normalized_name:
            keys.append(f"name:{normalized_name.casefold()}")
        if not keys:
            return None
        placeholders = ",".join("?" for _ in keys)
        with self.connect() as connection:
            row = connection.execute(
                f"SELECT * FROM validated_product_mapping WHERE lookup_key IN ({placeholders}) ORDER BY ean IS NOT NULL DESC LIMIT 1",
                keys,
            ).fetchone()
        return dict(row) if row else None

    def save_review(self, product_id: str, decision: str, original: dict[str, Any],
                    result: dict[str, Any], reviewer: str = "user") -> None:
        with self.connect() as connection:
            connection.execute(
                "INSERT INTO review_decision(product_id, decision, original_json, result_json, reviewer) VALUES (?, ?, ?, ?, ?)",
                (product_id, decision, json.dumps(original, default=str), json.dumps(result, default=str), reviewer),
            )
            if decision == "ACCEPT":
                ean = str(result.get("ean") or "").strip()
                name = str(result.get("nom_normalise") or "").strip()
                key = f"ean:{ean}" if ean else f"name:{name.casefold()}"
                connection.execute(
                    """INSERT OR REPLACE INTO validated_product_mapping
                    (lookup_key, ean, raw_name, normalized_name, taxonomy, validation_source)
                    VALUES (?, ?, ?, ?, ?, 'HUMAN')""",
                    (key, ean or None, original.get("nom"), name, result.get("taxonomie_finale")),
                )
