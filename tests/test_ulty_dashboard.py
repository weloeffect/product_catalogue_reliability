from __future__ import annotations

from fastapi.testclient import TestClient

from src.ulty_dashboard.config import DashboardSettings
from src.ulty_dashboard.main import create_app
from src.ulty_integration.service import SyncService
from src.ulty_integration.state import SyncState


class Source:
    def products(self):
        return [
            {
                "id": "valid-product", "status": "ACTIVE", "eans": ["3760123456784"],
                "name": "Organic apples", "vat_rate": "5.5", "price": "3.49", "price_type": "KG",
            },
            {
                "id": "missing-ean", "status": "ACTIVE", "eans": [],
                "name": "Product without EAN", "vat_rate": "20", "price": "2.50", "price_type": "U",
            },
        ]

    def inventory(self):
        return [
            {"product_id": "valid-product", "stock": -3},
            {"product_id": "unknown-product", "stock": 4},
        ]


class Destination:
    def upsert_product(self, product):
        pass

    def update_stock(self, stock):
        pass


def build_dashboard(tmp_path):
    database = str(tmp_path / "dashboard.db")
    summary = SyncService(Source(), Destination(), SyncState(database), clamp_negative_stock=True).run()
    assert summary.products_synced == 1
    settings = DashboardSettings(database_path=database, api_key="dashboard-test")
    return TestClient(create_app(settings))


def headers():
    return {"X-Dashboard-API-Key": "dashboard-test"}


def test_dashboard_requires_authentication(tmp_path):
    client = build_dashboard(tmp_path)
    assert client.get("/health").status_code == 200
    assert client.get("/dashboard/summary").status_code == 401
    assert client.get("/dashboard/summary", headers={"X-Dashboard-API-Key": "wrong"}).status_code == 401


def test_summary_reports_latest_health_and_metrics(tmp_path):
    client = build_dashboard(tmp_path)
    response = client.get("/dashboard/summary", headers=headers())
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "WARNING"
    assert body["products"] == {
        "total": 2, "valid": 1, "rejected": 1, "missing_ean": 1, "multiple_eans": 0,
    }
    assert body["issues"]["negative_stock"] == 1
    assert body["issues"]["mapping_errors"] == 1
    assert body["sales_status"] == "API_UNAVAILABLE"


def test_mappings_issues_history_and_detail_endpoints(tmp_path):
    client = build_dashboard(tmp_path)
    valid = client.get(
        "/dashboard/mappings", headers=headers(), params={"mapping_status": "VALID"}
    ).json()
    assert [item["store_product_id"] for item in valid] == ["valid-product"]

    rejected = client.get("/dashboard/products/issues", headers=headers()).json()
    assert rejected[0]["issue_code"] == "missing_ean"

    stock = client.get("/dashboard/stock/issues", headers=headers()).json()
    assert {item["code"] for item in stock} == {"negative_stock", "unknown_product"}
    negative = next(item for item in stock if item["code"] == "negative_stock")
    assert negative["source_value"] == "-3"
    assert negative["transformed_value"] == "0"

    runs = client.get("/dashboard/synchronizations", headers=headers()).json()
    assert len(runs) == 1
    detail = client.get(f"/dashboard/synchronizations/{runs[0]['sync_id']}", headers=headers()).json()
    assert detail["products_received"] == 2
    assert len(detail["issues"]) == 3
    assert client.get("/dashboard/synchronizations/not-found", headers=headers()).status_code == 404


def test_technical_error_endpoint_is_empty_for_warning_run(tmp_path):
    client = build_dashboard(tmp_path)
    assert client.get("/dashboard/errors", headers=headers()).json() == []
