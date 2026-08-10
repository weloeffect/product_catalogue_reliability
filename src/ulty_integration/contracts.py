"""Validated source and destination data contracts."""

from __future__ import annotations

from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ProductStatus(StrEnum):
    ACTIVE = "ACTIVE"
    DRAFT = "DRAFT"
    ARCHIVED = "ARCHIVED"


class PriceType(StrEnum):
    U = "U"
    KG = "KG"
    GRMS = "GRMS"
    L = "L"


class StoreProduct(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(min_length=1)
    status: ProductStatus
    eans: list[str] = Field(default_factory=list)
    name: str = Field(min_length=1)
    vat_rate: Decimal = Field(ge=0)
    price: Decimal = Field(ge=0)
    price_type: PriceType

    @field_validator("eans")
    @classmethod
    def clean_eans(cls, values: list[str]) -> list[str]:
        return [str(value).strip() for value in values if str(value).strip()]


class InventoryItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    product_id: str = Field(min_length=1)
    stock: Decimal


class UltyProduct(BaseModel):
    ean: str
    externalId: str
    name: str
    description: str | None = None
    imageUrl: str | None = None
    restrictionType: str | None = None
    price: Decimal
    pricePolicy: PriceType
    vatRate: Decimal
    active: bool


class UltyStock(BaseModel):
    ean: str
    stock: Decimal


def is_valid_ean(value: str) -> bool:
    """Validate EAN-8, UPC/EAN-12, EAN-13, and GTIN-14 check digits."""
    if len(value) not in {8, 12, 13, 14} or not value.isdigit():
        return False
    digits = [int(char) for char in value]
    weighted = sum(digit * (3 if index % 2 == 0 else 1) for index, digit in enumerate(reversed(digits[:-1])))
    return (10 - weighted % 10) % 10 == digits[-1]
