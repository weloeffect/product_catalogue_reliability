"""Durable mappings and synchronization fingerprints."""

from __future__ import annotations

from contextlib import closing
from pathlib import Path
import sqlite3
from datetime import datetime, timezone
import json
from typing import Any
from uuid import uuid4


class SyncState:
    def __init__(self, database_path: str):
        self.path = Path(database_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self):
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize(self) -> None:
        with closing(self._connect()) as connection:
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS product_mapping (
                    product_id TEXT PRIMARY KEY, ean TEXT NOT NULL, status TEXT NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE UNIQUE INDEX IF NOT EXISTS idx_product_mapping_ean ON product_mapping(ean);
                CREATE TABLE IF NOT EXISTS fingerprints (
                    entity_type TEXT NOT NULL, entity_key TEXT NOT NULL, fingerprint TEXT NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY(entity_type, entity_key)
                );
                CREATE TABLE IF NOT EXISTS sync_runs (
                    sync_id TEXT PRIMARY KEY, started_at TEXT NOT NULL, completed_at TEXT NOT NULL,
                    status TEXT NOT NULL, duration_seconds REAL NOT NULL,
                    products_received INTEGER NOT NULL, products_synced INTEGER NOT NULL,
                    products_unchanged INTEGER NOT NULL, products_skipped INTEGER NOT NULL,
                    inventory_received INTEGER NOT NULL, stock_synced INTEGER NOT NULL,
                    stock_unchanged INTEGER NOT NULL, stock_skipped INTEGER NOT NULL,
                    issue_counts_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_sync_runs_started_at ON sync_runs(started_at DESC);
                CREATE TABLE IF NOT EXISTS sync_issues (
                    issue_id INTEGER PRIMARY KEY AUTOINCREMENT, sync_id TEXT NOT NULL,
                    entity TEXT NOT NULL, entity_id TEXT, ean TEXT, product_name TEXT,
                    code TEXT NOT NULL, message TEXT NOT NULL, source_value TEXT,
                    transformed_value TEXT, created_at TEXT NOT NULL,
                    FOREIGN KEY(sync_id) REFERENCES sync_runs(sync_id)
                );
                CREATE INDEX IF NOT EXISTS idx_sync_issues_sync_id ON sync_issues(sync_id);
                CREATE INDEX IF NOT EXISTS idx_sync_issues_code ON sync_issues(code);
                CREATE INDEX IF NOT EXISTS idx_sync_issues_entity_id ON sync_issues(entity_id);
                CREATE TABLE IF NOT EXISTS product_observations (
                    store_product_id TEXT PRIMARY KEY, ean TEXT, product_name TEXT,
                    product_status TEXT, mapping_status TEXT NOT NULL, issue_code TEXT,
                    sync_id TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_product_observations_ean ON product_observations(ean);
                CREATE INDEX IF NOT EXISTS idx_product_observations_mapping_status
                    ON product_observations(mapping_status);
            """)
            connection.execute("PRAGMA optimize")
            connection.commit()

    def replace_mappings(self, mappings: dict[str, tuple[str, str]]) -> None:
        with closing(self._connect()) as connection:
            connection.execute("DELETE FROM product_mapping")
            connection.executemany(
                "INSERT INTO product_mapping(product_id, ean, status) VALUES (?, ?, ?)",
                [(product_id, ean, status) for product_id, (ean, status) in mappings.items()],
            )
            connection.commit()

    def ean_for(self, product_id: str) -> str | None:
        with closing(self._connect()) as connection:
            row = connection.execute("SELECT ean FROM product_mapping WHERE product_id = ?", (product_id,)).fetchone()
            return str(row["ean"]) if row else None

    def changed(self, entity_type: str, entity_key: str, fingerprint: str) -> bool:
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT fingerprint FROM fingerprints WHERE entity_type = ? AND entity_key = ?",
                (entity_type, entity_key),
            ).fetchone()
            return row is None or row["fingerprint"] != fingerprint

    def mark_synced(self, entity_type: str, entity_key: str, fingerprint: str) -> None:
        with closing(self._connect()) as connection:
            connection.execute(
                """INSERT INTO fingerprints(entity_type, entity_key, fingerprint) VALUES (?, ?, ?)
                   ON CONFLICT(entity_type, entity_key) DO UPDATE SET fingerprint=excluded.fingerprint,
                   updated_at=CURRENT_TIMESTAMP""",
                (entity_type, entity_key, fingerprint),
            )
            connection.commit()

    def record_run(
        self,
        summary: Any,
        started_at: datetime,
        completed_at: datetime,
        *,
        observations: list[dict[str, Any]],
    ) -> str:
        sync_id = f"SYNC-{started_at.strftime('%Y%m%d-%H%M%S')}-{uuid4().hex[:6].upper()}"
        status = "ERROR" if not summary.successful else ("WARNING" if summary.issues else "HEALTHY")
        with closing(self._connect()) as connection:
            connection.execute(
                """INSERT INTO sync_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    sync_id, started_at.isoformat(), completed_at.isoformat(), status,
                    max(0.0, (completed_at - started_at).total_seconds()),
                    summary.products_received, summary.products_synced, summary.products_unchanged,
                    summary.products_skipped, summary.inventory_received, summary.stock_synced,
                    summary.stock_unchanged, summary.stock_skipped,
                    json.dumps(summary.issue_counts(), sort_keys=True),
                ),
            )
            now = datetime.now(timezone.utc).isoformat()
            connection.executemany(
                """INSERT INTO sync_issues(
                       sync_id, entity, entity_id, ean, product_name, code, message,
                       source_value, transformed_value, created_at
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                [
                    (
                        sync_id, issue.entity, issue.entity_id, issue.ean, issue.product_name,
                        issue.code, issue.message, issue.source_value, issue.transformed_value, now,
                    )
                    for issue in summary.issues
                ],
            )
            connection.executemany(
                """INSERT INTO product_observations(
                       store_product_id, ean, product_name, product_status, mapping_status,
                       issue_code, sync_id, updated_at
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(store_product_id) DO UPDATE SET
                       ean=excluded.ean, product_name=excluded.product_name,
                       product_status=excluded.product_status, mapping_status=excluded.mapping_status,
                       issue_code=excluded.issue_code, sync_id=excluded.sync_id,
                       updated_at=excluded.updated_at""",
                [
                    (
                        item["store_product_id"], item.get("ean"), item.get("product_name"),
                        item.get("product_status"), item["mapping_status"], item.get("issue_code"),
                        sync_id, now,
                    )
                    for item in observations
                ],
            )
            connection.commit()
        return sync_id
