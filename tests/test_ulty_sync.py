from __future__ import annotations

from pathlib import Path

from src.ulty_integration.contracts import is_valid_ean
from src.ulty_integration.service import SyncService
from src.ulty_integration.state import SyncState


class Source:
    def __init__(self, products, inventory):
        self._products = products
        self._inventory = inventory

    def products(self):
        return self._products

    def inventory(self):
        return self._inventory


class Destination:
    def __init__(self):
        self.products = []
        self.stock = []

    def upsert_product(self, product):
        self.products.append(product)

    def update_stock(self, stock):
        self.stock.append(stock)


def product(product_id="product-1", eans=None, status="ACTIVE", **overrides):
    value = {
        "id": product_id,
        "status": status,
        "eans": ["3760123456784"] if eans is None else eans,
        "name": "Organic apples",
        "vat_rate": "5.5",
        "price": "3.49",
        "price_type": "KG",
    }
    value.update(overrides)
    return value


def service(tmp_path: Path, products, inventory, **options):
    destination = Destination()
    instance = SyncService(
        Source(products, inventory), destination, SyncState(str(tmp_path / "state.db")), **options
    )
    return instance, destination


def test_ean_checksum_validation():
    assert is_valid_ean("3760123456784")
    assert is_valid_ean("12345670")
    assert not is_valid_ean("3760123456780")
    assert not is_valid_ean("not-an-ean")


def test_complete_product_and_stock_sync(tmp_path):
    runner, destination = service(
        tmp_path, [product()], [{"product_id": "product-1", "stock": 42}]
    )
    summary = runner.run()

    assert summary.successful
    assert summary.products_synced == 1
    assert summary.stock_synced == 1
    assert destination.products[0].ean == "3760123456784"
    assert destination.products[0].externalId == "product-1"
    assert destination.products[0].active is True
    assert destination.stock[0].stock == 42


def test_invalid_ambiguous_and_duplicate_eans_are_skipped(tmp_path):
    products = [
        product("missing", []),
        product("multiple", ["3760123456784", "12345670"]),
        product("invalid", ["3760123456780"]),
        product("duplicate-a"),
        product("duplicate-b"),
    ]
    runner, destination = service(tmp_path, products, [])
    summary = runner.run()

    assert summary.products_skipped == 5
    assert summary.issue_counts() == {
        "missing_ean": 1,
        "multiple_eans": 1,
        "invalid_ean": 1,
        "duplicate_ean": 2,
    }
    assert destination.products == []


def test_draft_is_skipped_and_archived_is_disabled(tmp_path):
    runner, destination = service(
        tmp_path,
        [product("draft", status="DRAFT"), product("archived", status="ARCHIVED")],
        [],
    )
    summary = runner.run()

    assert summary.products_skipped == 1
    assert summary.products_synced == 1
    assert destination.products[0].active is False


def test_negative_stock_is_reported_and_optionally_clamped(tmp_path):
    runner, destination = service(
        tmp_path, [product()], [{"product_id": "product-1", "stock": -3}], clamp_negative_stock=True
    )
    summary = runner.run()

    assert summary.issue_counts() == {"negative_stock": 1}
    assert destination.stock[0].stock == 0


def test_unknown_inventory_product_is_rejected(tmp_path):
    runner, destination = service(tmp_path, [], [{"product_id": "unknown", "stock": 4}])
    summary = runner.run()

    assert summary.stock_skipped == 1
    assert summary.issue_counts() == {"unknown_product": 1}
    assert destination.stock == []


def test_unchanged_records_are_not_sent_twice(tmp_path):
    source = Source([product()], [{"product_id": "product-1", "stock": 42}])
    destination = Destination()
    state = SyncState(str(tmp_path / "state.db"))

    first = SyncService(source, destination, state).run()
    second = SyncService(source, destination, state).run()

    assert first.products_synced == first.stock_synced == 1
    assert second.products_unchanged == second.stock_unchanged == 1
    assert len(destination.products) == len(destination.stock) == 1


def test_dry_run_validates_without_writing_destination(tmp_path):
    runner, destination = service(
        tmp_path, [product()], [{"product_id": "product-1", "stock": 2}], dry_run=True
    )
    summary = runner.run()

    assert summary.products_synced == summary.stock_synced == 1
    assert destination.products == []
    assert destination.stock == []
