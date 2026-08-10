"""Orchestration and business rules for a complete synchronization run."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
import hashlib
import json
import logging
from typing import Any, Protocol
from datetime import datetime, timezone

from pydantic import ValidationError

from .contracts import InventoryItem, ProductStatus, StoreProduct, UltyProduct, UltyStock, is_valid_ean
from .state import SyncState

LOGGER = logging.getLogger(__name__)


class Source(Protocol):
    def products(self) -> list[dict[str, Any]]: ...
    def inventory(self) -> list[dict[str, Any]]: ...


class Destination(Protocol):
    def upsert_product(self, product: UltyProduct) -> None: ...
    def update_stock(self, stock: UltyStock) -> None: ...


@dataclass(frozen=True)
class SyncIssue:
    entity: str
    entity_id: str | None
    code: str
    message: str
    ean: str | None = None
    product_name: str | None = None
    source_value: str | None = None
    transformed_value: str | None = None


@dataclass
class SyncSummary:
    products_received: int = 0
    products_synced: int = 0
    products_unchanged: int = 0
    products_skipped: int = 0
    inventory_received: int = 0
    stock_synced: int = 0
    stock_unchanged: int = 0
    stock_skipped: int = 0
    issues: list[SyncIssue] = field(default_factory=list)

    @property
    def successful(self) -> bool:
        return not any(issue.code == "destination_error" for issue in self.issues)

    def issue_counts(self) -> dict[str, int]:
        return dict(Counter(issue.code for issue in self.issues))


class SyncService:
    def __init__(
        self,
        source: Source,
        destination: Destination,
        state: SyncState,
        *,
        clamp_negative_stock: bool = False,
        dry_run: bool = False,
    ):
        self.source = source
        self.destination = destination
        self.state = state
        self.clamp_negative_stock = clamp_negative_stock
        self.dry_run = dry_run

    def run(self) -> SyncSummary:
        summary = SyncSummary()
        started_at = datetime.now(timezone.utc)
        LOGGER.info("ULTY synchronization started")
        raw_products: list[dict[str, Any]] = []
        try:
            raw_products = self.source.products()
            _, mappings = self._prepare_products(raw_products, summary)
            self.state.replace_mappings({key: (ean, product.status.value) for key, (ean, product) in mappings.items()})
            for product_id, (ean, product) in mappings.items():
                self._sync_product(product_id, ean, product, summary)
            self._sync_inventory(self.source.inventory(), summary)
            return summary
        except Exception as exc:
            summary.issues.append(SyncIssue("technical", None, "destination_error", str(exc)))
            LOGGER.exception("ULTY synchronization aborted")
            raise
        finally:
            observations = self._observations(raw_products, summary)
            sync_id = self.state.record_run(
                summary, started_at, datetime.now(timezone.utc), observations=observations
            )
            LOGGER.info("ULTY synchronization completed (%s): %s", sync_id, summary)

    def _prepare_products(
        self, records: list[dict[str, Any]], summary: SyncSummary
    ) -> tuple[list[StoreProduct], dict[str, tuple[str, StoreProduct]]]:
        summary.products_received = len(records)
        valid: list[tuple[StoreProduct, str]] = []
        for raw in records:
            entity_id = str(raw.get("id")) if raw.get("id") is not None else None
            try:
                product = StoreProduct.model_validate(raw)
            except ValidationError as exc:
                self._skip_product(summary, entity_id, "invalid_product", str(exc))
                continue
            if product.status is ProductStatus.DRAFT:
                self._skip_product(summary, product.id, "draft_product", "DRAFT products are not published")
                continue
            if len(product.eans) != 1:
                code = "missing_ean" if not product.eans else "multiple_eans"
                self._skip_product(summary, product.id, code, f"Expected exactly one EAN, received {len(product.eans)}")
                continue
            ean = product.eans[0]
            if not is_valid_ean(ean):
                self._skip_product(summary, product.id, "invalid_ean", f"Invalid EAN: {ean}")
                continue
            valid.append((product, ean))

        by_ean: dict[str, list[str]] = defaultdict(list)
        for product, ean in valid:
            by_ean[ean].append(product.id)
        duplicates = {ean for ean, ids in by_ean.items() if len(ids) > 1}
        mappings: dict[str, tuple[str, StoreProduct]] = {}
        for product, ean in valid:
            if ean in duplicates:
                self._skip_product(summary, product.id, "duplicate_ean", f"EAN {ean} belongs to multiple products")
            else:
                mappings[product.id] = (ean, product)
        return [product for product, _ in valid], mappings

    def _sync_product(self, product_id: str, ean: str, source: StoreProduct, summary: SyncSummary) -> None:
        product = UltyProduct(
            ean=ean,
            externalId=product_id,
            name=source.name,
            price=source.price,
            pricePolicy=source.price_type,
            vatRate=source.vat_rate,
            active=source.status is ProductStatus.ACTIVE,
        )
        fingerprint = _fingerprint(product)
        if not self.state.changed("product", ean, fingerprint):
            summary.products_unchanged += 1
            return
        try:
            if not self.dry_run:
                self.destination.upsert_product(product)
                self.state.mark_synced("product", ean, fingerprint)
            summary.products_synced += 1
        except Exception as exc:  # destination adapters normalize transport failures
            summary.products_skipped += 1
            summary.issues.append(SyncIssue(
                "product", product_id, "destination_error", str(exc), ean=ean, product_name=source.name
            ))
            LOGGER.exception("Failed to synchronize product %s", product_id)

    def _sync_inventory(self, records: list[dict[str, Any]], summary: SyncSummary) -> None:
        summary.inventory_received = len(records)
        for raw in records:
            entity_id = str(raw.get("product_id")) if raw.get("product_id") is not None else None
            try:
                item = InventoryItem.model_validate(raw)
            except ValidationError as exc:
                self._skip_stock(summary, entity_id, "invalid_inventory", str(exc))
                continue
            ean = self.state.ean_for(item.product_id)
            if not ean:
                self._skip_stock(summary, item.product_id, "unknown_product", "No valid UUID-to-EAN mapping")
                continue
            value = item.stock
            if value < 0:
                original = value
                if self.clamp_negative_stock:
                    value = Decimal("0")
                summary.issues.append(SyncIssue(
                    "stock", item.product_id, "negative_stock", f"Source stock is {original}",
                    ean=ean, source_value=str(original), transformed_value=str(value),
                ))
            stock = UltyStock(ean=ean, stock=value)
            fingerprint = _fingerprint(stock)
            if not self.state.changed("stock", ean, fingerprint):
                summary.stock_unchanged += 1
                continue
            try:
                if not self.dry_run:
                    self.destination.update_stock(stock)
                    self.state.mark_synced("stock", ean, fingerprint)
                summary.stock_synced += 1
            except Exception as exc:
                summary.stock_skipped += 1
                summary.issues.append(SyncIssue(
                    "stock", item.product_id, "destination_error", str(exc), ean=ean,
                    source_value=str(item.stock), transformed_value=str(value),
                ))
                LOGGER.exception("Failed to synchronize stock for %s", item.product_id)

    @staticmethod
    def _skip_product(summary: SyncSummary, entity_id: str | None, code: str, message: str) -> None:
        summary.products_skipped += 1
        summary.issues.append(SyncIssue("product", entity_id, code, message))

    @staticmethod
    def _skip_stock(summary: SyncSummary, entity_id: str | None, code: str, message: str) -> None:
        summary.stock_skipped += 1
        summary.issues.append(SyncIssue("stock", entity_id, code, message))

    @staticmethod
    def _observations(records: list[dict[str, Any]], summary: SyncSummary) -> list[dict[str, Any]]:
        product_issues = {
            issue.entity_id: issue.code for issue in summary.issues
            if issue.entity == "product" and issue.entity_id
        }
        observations = []
        for raw in records:
            product_id = str(raw.get("id", ""))
            if not product_id:
                continue
            eans = raw.get("eans") if isinstance(raw.get("eans"), list) else []
            code = product_issues.get(product_id)
            observations.append({
                "store_product_id": product_id,
                "ean": str(eans[0]) if len(eans) == 1 else None,
                "product_name": raw.get("name"),
                "product_status": raw.get("status"),
                "mapping_status": "VALID" if code is None else "REJECTED",
                "issue_code": code,
            })
        return observations


def _fingerprint(model: UltyProduct | UltyStock) -> str:
    encoded = json.dumps(model.model_dump(mode="json"), sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()
