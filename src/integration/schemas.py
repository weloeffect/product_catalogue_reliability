"""Pydantic API contracts."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator


class OrderStatus(StrEnum):
    received = "received"
    accepted = "accepted"
    preparing = "preparing"
    ready = "ready"
    picked_up = "picked_up"
    delivered = "delivered"


class ProductCreate(BaseModel):
    model_config = ConfigDict(json_schema_extra={"example": {
        "name": "Classic Burger", "description": "Beef, lettuce and tomato",
        "price": "12.90", "currency": "EUR", "category": "Burgers", "active": True,
    }})

    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)
    price: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    currency: str = Field(default="EUR", min_length=3, max_length=3)
    category: str = Field(min_length=1, max_length=100)
    active: bool = True

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        return value.upper()


class ProductUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    price: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    category: str | None = Field(default=None, min_length=1, max_length=100)

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str | None) -> str | None:
        return value.upper() if value else value


class ProductSync(BaseModel):
    id: str
    name: str
    description: str
    price: Decimal
    currency: str
    category: str
    active: bool


class ProductResponse(ProductSync):
    model_config = ConfigDict(from_attributes=True)

    created_at: datetime
    updated_at: datetime


class RestaurantProductResponse(ProductResponse):
    sync_status: str
    last_synced_at: datetime | None


class SimulatedOrderItem(BaseModel):
    product_id: str
    quantity: int = Field(ge=1, le=100)


class SimulatedOrderCreate(BaseModel):
    model_config = ConfigDict(json_schema_extra={"example": {
        "customer_name": "Alex Martin", "delivery_address": "10 Market Street, Paris",
        "items": [{"product_id": "replace-with-product-id", "quantity": 2}],
    }})

    customer_name: str = Field(min_length=1, max_length=200)
    delivery_address: str = Field(min_length=1, max_length=1000)
    items: list[SimulatedOrderItem] = Field(min_length=1)


class OrderItemPayload(BaseModel):
    product_id: str
    product_name: str
    unit_price: Decimal
    quantity: int = Field(ge=1)
    line_total: Decimal


class OrderReceive(BaseModel):
    id: str
    customer_name: str
    delivery_address: str
    total_amount: Decimal
    currency: str
    items: list[OrderItemPayload] = Field(min_length=1)


class OrderItemResponse(OrderItemPayload):
    model_config = ConfigDict(from_attributes=True)


class OrderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    customer_name: str
    delivery_address: str
    total_amount: Decimal
    currency: str
    status: OrderStatus
    items: list[OrderItemResponse]
    created_at: datetime
    updated_at: datetime


class OrderStatusUpdate(BaseModel):
    status: OrderStatus


class OrderStatusRecord(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    status: OrderStatus
    created_at: datetime


class ExchangeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    direction: str
    method: str
    endpoint: str
    entity_id: str | None
    request_json: dict | list | None
    response_json: dict | list | None
    status_code: int
    success: bool
    error: str | None
    created_at: datetime
