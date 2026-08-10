"""Populate an empty ULTY monitoring database with realistic demo records."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import sqlite3

from dotenv import load_dotenv

from src.ulty_integration.config import Settings
from src.ulty_integration.service import SyncIssue, SyncSummary
from src.ulty_integration.state import SyncState


PRODUCTS = [
    {
        "store_product_id": "b2fd56c0-a239-4c83-bc76-8407ac47e826",
        "ean": "3760123456784",
        "product_name": "POM. BIO 1KG CAT 1 ORI. FR",
        "product_status": "ACTIVE",
        "mapping_status": "VALID",
        "issue_code": None,
    },
    {
        "store_product_id": "47a4329f-505e-4431-bbbe-7c9a882214b1",
        "ean": "3017620422003",
        "product_name": "PATE A TARTINER NOISETTES 400G",
        "product_status": "ACTIVE",
        "mapping_status": "VALID",
        "issue_code": None,
    },
    {
        "store_product_id": "14de83ec-ad88-4e35-a2fa-115b52dd8983",
        "ean": "5449000000996",
        "product_name": "EAU PETILLANTE 1L",
        "product_status": "ACTIVE",
        "mapping_status": "VALID",
        "issue_code": None,
    },
    {
        "store_product_id": "237bcd6b-a4b0-4591-ac84-b51897621c95",
        "ean": None,
        "product_name": "PRODUIT SANS EAN",
        "product_status": "ACTIVE",
        "mapping_status": "REJECTED",
        "issue_code": "missing_ean",
    },
    {
        "store_product_id": "9fc084fe-3437-4925-b0a1-e73b72a19e83",
        "ean": None,
        "product_name": "JUS ORANGE FORMAT MULTIPLE",
        "product_status": "ACTIVE",
        "mapping_status": "REJECTED",
        "issue_code": "multiple_eans",
    },
    {
        "store_product_id": "35d68602-357b-441f-bc7f-8d62a831f303",
        "ean": None,
        "product_name": "ANCIEN PRODUIT BROUILLON",
        "product_status": "DRAFT",
        "mapping_status": "REJECTED",
        "issue_code": "draft_product",
    },
]


def summary(**values) -> SyncSummary:
    base = {
        "products_received": 0,
        "products_synced": 0,
        "products_unchanged": 0,
        "products_skipped": 0,
        "inventory_received": 0,
        "stock_synced": 0,
        "stock_unchanged": 0,
        "stock_skipped": 0,
    }
    base.update(values)
    issues = base.pop("issues", [])
    return SyncSummary(**base, issues=issues)


def main() -> int:
    load_dotenv()
    try:
        database_path = Settings.from_env().state_database
    except ValueError:
        database_path = "data/ulty_sync.db"
    state = SyncState(database_path)
    with sqlite3.connect(database_path) as connection:
        existing = connection.execute("SELECT COUNT(*) FROM sync_runs").fetchone()[0]
    if existing:
        print(f"Demo seed skipped: {database_path} already contains {existing} synchronization run(s).")
        return 0

    state.replace_mappings({
        item["store_product_id"]: (item["ean"], item["product_status"])
        for item in PRODUCTS if item["mapping_status"] == "VALID"
    })
    now = datetime.now(timezone.utc)
    runs = [
        (
            now - timedelta(days=1, minutes=4),
            summary(products_received=10250, products_synced=10100, products_skipped=150,
                    inventory_received=10180, stock_synced=10177, stock_skipped=3),
        ),
        (
            now - timedelta(hours=2),
            summary(
                products_received=10250, products_unchanged=10100, products_skipped=150,
                inventory_received=10180, stock_synced=284, stock_unchanged=9885, stock_skipped=3,
                issues=[
                    SyncIssue("stock", "b2fd56c0-a239-4c83-bc76-8407ac47e826", "negative_stock",
                              "Source stock is -3", ean="3760123456784", product_name="POM. BIO 1KG CAT 1 ORI. FR",
                              source_value="-3", transformed_value="0"),
                    SyncIssue("stock", "unknown-demo-product", "unknown_product",
                              "No valid UUID-to-EAN mapping", source_value="12"),
                ],
            ),
        ),
        (
            now - timedelta(minutes=45),
            summary(
                issues=[SyncIssue("technical", None, "destination_error",
                                  "GET /inventory failed after 3 attempts: HTTP 503 Service Unavailable")]
            ),
        ),
        (
            now - timedelta(minutes=5),
            summary(
                products_received=10250, products_synced=18, products_unchanged=10082, products_skipped=150,
                inventory_received=10180, stock_synced=126, stock_unchanged=10043, stock_skipped=3,
                issues=[
                    SyncIssue("product", "237bcd6b-a4b0-4591-ac84-b51897621c95", "missing_ean",
                              "Expected exactly one EAN, received 0", product_name="PRODUIT SANS EAN"),
                    SyncIssue("product", "9fc084fe-3437-4925-b0a1-e73b72a19e83", "multiple_eans",
                              "Expected exactly one EAN, received 2", product_name="JUS ORANGE FORMAT MULTIPLE"),
                    SyncIssue("stock", "14de83ec-ad88-4e35-a2fa-115b52dd8983", "negative_stock",
                              "Source stock is -1", ean="5449000000996", product_name="EAU PETILLANTE 1L",
                              source_value="-1", transformed_value="0"),
                ],
            ),
        ),
    ]
    for started_at, run_summary in runs:
        duration = Decimal("18.4") if run_summary.inventory_received else Decimal("3.2")
        state.record_run(
            run_summary,
            started_at,
            started_at + timedelta(seconds=float(duration)),
            observations=PRODUCTS,
        )
    print(f"Seeded {database_path} with {len(runs)} synchronization runs and {len(PRODUCTS)} products.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
