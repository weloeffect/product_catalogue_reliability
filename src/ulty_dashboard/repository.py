"""Read-only SQLite queries used by the monitoring API."""

from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3
from typing import Any

from src.ulty_integration.state import SyncState


class DashboardRepository:
    def __init__(self, database_path: str):
        self.path = Path(database_path)
        SyncState(database_path)  # ensure the monitoring schema exists

    def _connect(self):
        connection = sqlite3.connect(f"file:{self.path.as_posix()}?mode=ro", uri=True)
        connection.row_factory = sqlite3.Row
        return connection

    def _all(self, sql: str, parameters: tuple = ()) -> list[dict[str, Any]]:
        with closing(self._connect()) as connection:
            return [dict(row) for row in connection.execute(sql, parameters).fetchall()]

    def _one(self, sql: str, parameters: tuple = ()) -> dict[str, Any] | None:
        rows = self._all(sql, parameters)
        return rows[0] if rows else None

    def summary(self) -> dict[str, Any]:
        latest = self._one("SELECT * FROM sync_runs ORDER BY started_at DESC LIMIT 1")
        mapping = self._one("""
            SELECT COUNT(*) AS total,
                   SUM(CASE WHEN mapping_status = 'VALID' THEN 1 ELSE 0 END) AS valid,
                   SUM(CASE WHEN mapping_status != 'VALID' THEN 1 ELSE 0 END) AS rejected,
                   SUM(CASE WHEN issue_code = 'missing_ean' THEN 1 ELSE 0 END) AS missing_ean,
                   SUM(CASE WHEN issue_code = 'multiple_eans' THEN 1 ELSE 0 END) AS multiple_eans
            FROM product_observations
        """) or {}
        issue_totals = self._one("""
            SELECT COUNT(*) AS issues_today,
                   SUM(CASE WHEN code = 'negative_stock' THEN 1 ELSE 0 END) AS negative_stock,
                   SUM(CASE WHEN code = 'unknown_product' THEN 1 ELSE 0 END) AS mapping_errors,
                   SUM(CASE WHEN code = 'destination_error' THEN 1 ELSE 0 END) AS technical_errors
            FROM sync_issues WHERE date(created_at) = date('now')
        """) or {}
        if latest:
            latest["issue_counts"] = json.loads(latest.pop("issue_counts_json"))
        return {
            "status": latest["status"] if latest else "UNKNOWN",
            "latest_run": latest,
            "products": {key: int(value or 0) for key, value in mapping.items()},
            "issues": {key: int(value or 0) for key, value in issue_totals.items()},
            "sales_status": "API_UNAVAILABLE",
        }

    def runs(self, *, status: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        where, params = ("WHERE status = ?", (status,)) if status else ("", ())
        rows = self._all(
            f"SELECT * FROM sync_runs {where} ORDER BY started_at DESC LIMIT ?", (*params, limit)
        )
        for row in rows:
            row["issue_counts"] = json.loads(row.pop("issue_counts_json"))
        return rows

    def run(self, sync_id: str) -> dict[str, Any] | None:
        row = self._one("SELECT * FROM sync_runs WHERE sync_id = ?", (sync_id,))
        if not row:
            return None
        row["issue_counts"] = json.loads(row.pop("issue_counts_json"))
        row["issues"] = self._all(
            "SELECT * FROM sync_issues WHERE sync_id = ? ORDER BY issue_id", (sync_id,)
        )
        return row

    def mappings(
        self, *, query: str | None = None, status: str | None = None, limit: int = 500
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if query:
            clauses.append("(store_product_id LIKE ? OR ean LIKE ? OR product_name LIKE ?)")
            term = f"%{query}%"
            params.extend([term, term, term])
        if status:
            clauses.append("mapping_status = ?")
            params.append(status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        return self._all(
            f"SELECT * FROM product_observations {where} ORDER BY product_name, store_product_id LIMIT ?",
            (*params, limit),
        )

    def product_issues(self, *, code: str | None = None, limit: int = 500) -> list[dict[str, Any]]:
        clause, params = ("AND issue_code = ?", (code,)) if code else ("", ())
        return self._all(
            f"""SELECT * FROM product_observations
                WHERE mapping_status != 'VALID' {clause}
                ORDER BY updated_at DESC LIMIT ?""",
            (*params, limit),
        )

    def stock_issues(self, *, code: str | None = None, limit: int = 500) -> list[dict[str, Any]]:
        clause, params = ("AND i.code = ?", (code,)) if code else ("", ())
        return self._all(
            f"""SELECT i.*, p.product_name FROM sync_issues i
                LEFT JOIN product_observations p ON p.store_product_id = i.entity_id
                WHERE i.entity = 'stock' {clause}
                ORDER BY i.created_at DESC LIMIT ?""",
            (*params, limit),
        )

    def technical_errors(self, limit: int = 500) -> list[dict[str, Any]]:
        return self._all(
            """SELECT * FROM sync_issues WHERE code = 'destination_error'
               ORDER BY created_at DESC LIMIT ?""",
            (limit,),
        )
