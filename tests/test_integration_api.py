from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from src.integration.client import IntegrationResponse
from src.integration.config import Settings
from src.integration.main import create_app


class LocalIntegrationClient:
    """Routes outbound integration calls back through the test ASGI app."""

    def __init__(self, client: TestClient):
        self.client = client

    def request(self, method, path, *, headers, json):
        response = self.client.request(method, path, headers=headers, json=json)
        return IntegrationResponse(
            status_code=response.status_code,
            body=response.json() if response.content else None,
            error=None if response.is_success else response.json().get("detail", "Integration failed"),
        )


class FailedIntegrationClient:
    def request(self, method, path, *, headers, json):
        return IntegrationResponse(502, None, "simulated connection failure")


@pytest.fixture
def api(tmp_path):
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'integration.db'}",
        restaurant_api_key="restaurant-test",
        marketplace_api_key="marketplace-test",
        api_base_url="http://testserver",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        app.state.integration_client = LocalIntegrationClient(client)
        yield app, client


def restaurant_headers():
    return {"X-Restaurant-API-Key": "restaurant-test"}


def marketplace_headers():
    return {"X-Marketplace-API-Key": "marketplace-test"}


def create_product(client, **overrides):
    payload = {
        "name": "Classic Burger", "description": "Beef and salad", "price": "12.90",
        "currency": "EUR", "category": "Burgers", "active": True,
    }
    payload.update(overrides)
    return client.post("/api/v1/restaurant/products", headers=restaurant_headers(), json=payload)


def test_product_create_update_activation_and_marketplace_sync(api):
    _, client = api
    created = create_product(client)
    assert created.status_code == 201
    product = created.json()
    assert product["sync_status"] == "synced"

    updated = client.patch(
        f"/api/v1/restaurant/products/{product['id']}", headers=restaurant_headers(), json={"price": "14.50"}
    )
    assert updated.status_code == 200
    assert updated.json()["price"] == "14.50"

    deactivated = client.post(
        f"/api/v1/restaurant/products/{product['id']}/deactivate", headers=restaurant_headers()
    )
    assert deactivated.status_code == 200
    assert deactivated.json()["active"] is False
    activated = client.post(
        f"/api/v1/restaurant/products/{product['id']}/activate", headers=restaurant_headers()
    )
    assert activated.status_code == 200

    marketplace = client.get("/api/v1/marketplace/products", headers=marketplace_headers()).json()
    assert marketplace[0]["id"] == product["id"]
    assert marketplace[0]["price"] == "14.50"
    assert marketplace[0]["active"] is True


def test_complete_order_callback_and_forward_only_lifecycle(api):
    _, client = api
    product_id = create_product(client).json()["id"]
    response = client.post(
        "/api/v1/marketplace/orders/simulate", headers=marketplace_headers(),
        json={
            "customer_name": "Alex Martin", "delivery_address": "10 Market Street",
            "items": [{"product_id": product_id, "quantity": 2}],
        },
    )
    assert response.status_code == 201
    order = response.json()
    assert order["status"] == "received"
    assert order["total_amount"] == "25.80"

    invalid = client.patch(
        f"/api/v1/restaurant/orders/{order['id']}/status", headers=restaurant_headers(), json={"status": "ready"}
    )
    assert invalid.status_code == 409

    for next_status in ["accepted", "preparing", "ready", "picked_up", "delivered"]:
        advanced = client.patch(
            f"/api/v1/restaurant/orders/{order['id']}/status",
            headers=restaurant_headers(), json={"status": next_status},
        )
        assert advanced.status_code == 200
        assert advanced.json()["status"] == next_status

    repeated = client.patch(
        f"/api/v1/restaurant/orders/{order['id']}/status",
        headers=restaurant_headers(), json={"status": "delivered"},
    )
    assert repeated.status_code == 409
    history = client.get(
        f"/api/v1/restaurant/orders/{order['id']}/history", headers=restaurant_headers()
    ).json()
    assert [entry["status"] for entry in history] == [
        "received", "accepted", "preparing", "ready", "picked_up", "delivered"
    ]


def test_auth_validation_not_found_and_inactive_product(api):
    _, client = api
    assert client.get("/api/v1/restaurant/products").status_code == 401
    assert client.get(
        "/api/v1/restaurant/products", headers={"X-Restaurant-API-Key": "wrong"}
    ).status_code == 401
    assert client.patch(
        "/api/v1/restaurant/products/missing", headers=restaurant_headers(), json={"price": 2}
    ).status_code == 404
    assert create_product(client, price=-1).status_code == 422

    product_id = create_product(client).json()["id"]
    client.post(f"/api/v1/restaurant/products/{product_id}/deactivate", headers=restaurant_headers())
    response = client.post(
        "/api/v1/marketplace/orders/simulate", headers=marketplace_headers(),
        json={"customer_name": "A", "delivery_address": "B", "items": [{"product_id": product_id, "quantity": 1}]},
    )
    assert response.status_code == 409


def test_failed_sync_returns_502_and_is_fully_audited(api):
    app, client = api
    app.state.integration_client = FailedIntegrationClient()
    response = create_product(client)
    assert response.status_code == 502

    products = client.get("/api/v1/restaurant/products", headers=restaurant_headers()).json()
    assert products[0]["sync_status"] == "failed"
    exchanges = client.get("/api/v1/exchanges", headers=restaurant_headers()).json()
    assert exchanges[0]["direction"] == "restaurant_to_marketplace"
    assert exchanges[0]["request_json"]["name"] == "Classic Burger"
    assert exchanges[0]["response_json"] is None
    assert exchanges[0]["status_code"] == 502
    assert exchanges[0]["success"] is False
    assert exchanges[0]["error"] == "simulated connection failure"


def test_openapi_documents_routes_and_api_key_schemes(api):
    _, client = api
    schema = client.get("/openapi.json").json()
    assert "/api/v1/restaurant/products" in schema["paths"]
    assert "/api/v1/marketplace/orders/simulate" in schema["paths"]
    assert set(schema["components"]["securitySchemes"]) == {"RestaurantApiKey", "MarketplaceApiKey"}


def test_sqlite_data_persists_across_app_instances(tmp_path: Path):
    database_url = f"sqlite:///{tmp_path / 'persistent.db'}"
    settings = Settings(database_url=database_url, restaurant_api_key="restaurant-test", marketplace_api_key="marketplace-test")
    first = create_app(settings)
    with TestClient(first) as client:
        response = client.put(
            "/api/v1/marketplace/products/persisted", headers=restaurant_headers(),
            json={
                "id": "persisted", "name": "Soup", "description": "", "price": "5.00",
                "currency": "EUR", "category": "Starters", "active": True,
            },
        )
        assert response.status_code == 200
    second = create_app(settings)
    with TestClient(second) as client:
        products = client.get("/api/v1/marketplace/products", headers=marketplace_headers()).json()
        assert [product["id"] for product in products] == ["persisted"]
