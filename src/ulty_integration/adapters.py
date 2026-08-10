"""Concrete adapters built on the generic JSON HTTP client."""

from __future__ import annotations

from .contracts import UltyProduct, UltyStock
from .http import JsonApiClient


class StoreApi:
    def __init__(self, client: JsonApiClient, products_path: str, inventory_path: str):
        self.client = client
        self.products_path = products_path
        self.inventory_path = inventory_path

    def products(self) -> list[dict]:
        return self.client.get_collection(self.products_path)

    def inventory(self) -> list[dict]:
        return self.client.get_collection(self.inventory_path)


class UltyApi:
    def __init__(self, client: JsonApiClient, products_path: str, stock_path: str):
        self.client = client
        self.products_path = products_path
        self.stock_path = stock_path

    def upsert_product(self, product: UltyProduct) -> None:
        self.client.upsert(self.products_path, product.ean, product.model_dump(mode="json"))

    def update_stock(self, stock: UltyStock) -> None:
        self.client.upsert(self.stock_path, stock.ean, stock.model_dump(mode="json"))
