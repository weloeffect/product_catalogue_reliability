"""FastAPI restaurant-marketplace integration simulator."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from functools import partial
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Security, status
from fastapi.security import APIKeyHeader
from sqlalchemy import select
from sqlalchemy.orm import Session

from .client import HttpIntegrationClient, audited_request
from .config import Settings
from .database import Base, build_engine, build_session_factory, session_dependency
from .models import (
    ExchangeLog, MarketplaceProduct, OrderItem, OrderStatusHistory, RestaurantOrder,
    RestaurantProduct, utcnow,
)
from .schemas import (
    ExchangeResponse, OrderItemPayload, OrderReceive, OrderResponse, OrderStatus,
    OrderStatusRecord, OrderStatusUpdate, ProductCreate, ProductResponse, ProductSync,
    ProductUpdate, RestaurantProductResponse, SimulatedOrderCreate,
)

API_PREFIX = "/api/v1"
ORDER_FLOW = [status.value for status in OrderStatus]


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    engine = build_engine(settings.database_url)
    session_factory = build_session_factory(engine)
    Base.metadata.create_all(engine)

    app = FastAPI(
        title="Restaurant-Marketplace Integration Simulator",
        version="1.0.0",
        description=(
            "A demonstration REST integration in which a restaurant synchronizes its catalogue "
            "with a marketplace and receives simulated marketplace orders."
        ),
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.integration_client = HttpIntegrationClient(settings.api_base_url, settings.request_timeout_seconds)

    get_session = partial(session_dependency, session_factory)
    restaurant_header = APIKeyHeader(name="X-Restaurant-API-Key", scheme_name="RestaurantApiKey", auto_error=False)
    marketplace_header = APIKeyHeader(name="X-Marketplace-API-Key", scheme_name="MarketplaceApiKey", auto_error=False)

    def require_restaurant_key(api_key: str | None = Security(restaurant_header)) -> None:
        if api_key != settings.restaurant_api_key:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing or invalid restaurant API key")

    def require_marketplace_key(api_key: str | None = Security(marketplace_header)) -> None:
        if api_key != settings.marketplace_api_key:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing or invalid marketplace API key")

    def require_either_key(
        restaurant_key: str | None = Security(restaurant_header),
        marketplace_key: str | None = Security(marketplace_header),
    ) -> None:
        if restaurant_key != settings.restaurant_api_key and marketplace_key != settings.marketplace_api_key:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing or invalid API key")

    def product_payload(product: RestaurantProduct) -> dict:
        return ProductSync.model_validate(product, from_attributes=True).model_dump(mode="json")

    def synchronize_product(session: Session, product: RestaurantProduct) -> None:
        path = f"{API_PREFIX}/marketplace/products/{product.id}"
        response = audited_request(
            session, app.state.integration_client,
            direction="restaurant_to_marketplace", method="PUT", path=path,
            entity_id=product.id,
            headers={"X-Restaurant-API-Key": settings.restaurant_api_key},
            payload=product_payload(product),
        )
        product.sync_status = "synced" if response.is_success else "failed"
        product.last_synced_at = utcnow() if response.is_success else None
        session.commit()
        session.refresh(product)
        if not response.is_success:
            code = status.HTTP_409_CONFLICT if response.status_code == 409 else status.HTTP_502_BAD_GATEWAY
            raise HTTPException(code, response.error or "Marketplace synchronization failed")

    @app.get("/health", tags=["System"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post(
        f"{API_PREFIX}/restaurant/products", response_model=RestaurantProductResponse,
        status_code=status.HTTP_201_CREATED, tags=["Restaurant products"],
        dependencies=[Depends(require_restaurant_key)],
    )
    def create_product(payload: ProductCreate, session: Session = Depends(get_session)):
        product = RestaurantProduct(id=str(uuid4()), **payload.model_dump(), sync_status="pending")
        session.add(product)
        session.commit()
        session.refresh(product)
        synchronize_product(session, product)
        return product

    @app.get(
        f"{API_PREFIX}/restaurant/products", response_model=list[RestaurantProductResponse],
        tags=["Restaurant products"], dependencies=[Depends(require_restaurant_key)],
    )
    def list_restaurant_products(session: Session = Depends(get_session)):
        return session.scalars(select(RestaurantProduct).order_by(RestaurantProduct.created_at)).all()

    @app.patch(
        f"{API_PREFIX}/restaurant/products/{{product_id}}", response_model=RestaurantProductResponse,
        tags=["Restaurant products"], dependencies=[Depends(require_restaurant_key)],
    )
    def update_product(product_id: str, payload: ProductUpdate, session: Session = Depends(get_session)):
        product = session.get(RestaurantProduct, product_id)
        if not product:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Restaurant product not found")
        changes = payload.model_dump(exclude_unset=True)
        if not changes:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "At least one product field is required")
        for field, value in changes.items():
            setattr(product, field, value)
        product.sync_status = "pending"
        session.commit()
        session.refresh(product)
        synchronize_product(session, product)
        return product

    def set_product_active(product_id: str, active: bool, session: Session):
        product = session.get(RestaurantProduct, product_id)
        if not product:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Restaurant product not found")
        product.active = active
        product.sync_status = "pending"
        session.commit()
        session.refresh(product)
        synchronize_product(session, product)
        return product

    @app.post(
        f"{API_PREFIX}/restaurant/products/{{product_id}}/activate", response_model=RestaurantProductResponse,
        tags=["Restaurant products"], dependencies=[Depends(require_restaurant_key)],
    )
    def activate_product(product_id: str, session: Session = Depends(get_session)):
        return set_product_active(product_id, True, session)

    @app.post(
        f"{API_PREFIX}/restaurant/products/{{product_id}}/deactivate", response_model=RestaurantProductResponse,
        tags=["Restaurant products"], dependencies=[Depends(require_restaurant_key)],
    )
    def deactivate_product(product_id: str, session: Session = Depends(get_session)):
        return set_product_active(product_id, False, session)

    @app.put(
        f"{API_PREFIX}/marketplace/products/{{product_id}}", response_model=ProductResponse,
        tags=["Marketplace products"], dependencies=[Depends(require_restaurant_key)],
    )
    def receive_product_sync(product_id: str, payload: ProductSync, session: Session = Depends(get_session)):
        if product_id != payload.id:
            raise HTTPException(status.HTTP_409_CONFLICT, "Path and payload product IDs do not match")
        product = session.get(MarketplaceProduct, product_id)
        values = payload.model_dump()
        if product:
            for field, value in values.items():
                setattr(product, field, value)
        else:
            product = MarketplaceProduct(**values)
            session.add(product)
        session.commit()
        session.refresh(product)
        return product

    @app.get(
        f"{API_PREFIX}/marketplace/products", response_model=list[ProductResponse],
        tags=["Marketplace products"], dependencies=[Depends(require_marketplace_key)],
    )
    def list_marketplace_products(session: Session = Depends(get_session)):
        return session.scalars(select(MarketplaceProduct).order_by(MarketplaceProduct.created_at)).all()

    @app.post(
        f"{API_PREFIX}/marketplace/orders/simulate", response_model=OrderResponse,
        status_code=status.HTTP_201_CREATED, tags=["Marketplace orders"],
        dependencies=[Depends(require_marketplace_key)],
    )
    def simulate_order(payload: SimulatedOrderCreate, session: Session = Depends(get_session)):
        item_payloads: list[OrderItemPayload] = []
        currencies: set[str] = set()
        total = Decimal("0.00")
        for requested in payload.items:
            product = session.get(MarketplaceProduct, requested.product_id)
            if not product:
                raise HTTPException(status.HTTP_404_NOT_FOUND, f"Marketplace product {requested.product_id} not found")
            if not product.active:
                raise HTTPException(status.HTTP_409_CONFLICT, f"Product {requested.product_id} is inactive")
            line_total = (product.price * requested.quantity).quantize(Decimal("0.01"))
            total += line_total
            currencies.add(product.currency)
            item_payloads.append(OrderItemPayload(
                product_id=product.id, product_name=product.name, unit_price=product.price,
                quantity=requested.quantity, line_total=line_total,
            ))
        if len(currencies) != 1:
            raise HTTPException(status.HTTP_409_CONFLICT, "All order items must use the same currency")
        order_id = str(uuid4())
        callback = OrderReceive(
            id=order_id, customer_name=payload.customer_name, delivery_address=payload.delivery_address,
            total_amount=total, currency=currencies.pop(), items=item_payloads,
        )
        path = f"{API_PREFIX}/restaurant/orders/receive"
        response = audited_request(
            session, app.state.integration_client,
            direction="marketplace_to_restaurant", method="POST", path=path,
            entity_id=order_id,
            headers={"X-Marketplace-API-Key": settings.marketplace_api_key}, payload=callback,
        )
        if not response.is_success:
            code = status.HTTP_409_CONFLICT if response.status_code == 409 else status.HTTP_502_BAD_GATEWAY
            raise HTTPException(code, response.error or "Restaurant order callback failed")
        return response.body

    @app.post(
        f"{API_PREFIX}/restaurant/orders/receive", response_model=OrderResponse,
        status_code=status.HTTP_201_CREATED, tags=["Restaurant orders"],
        dependencies=[Depends(require_marketplace_key)],
    )
    def receive_order(payload: OrderReceive, session: Session = Depends(get_session)):
        if session.get(RestaurantOrder, payload.id):
            raise HTTPException(status.HTTP_409_CONFLICT, "Order has already been received")
        calculated_total = sum((item.line_total for item in payload.items), Decimal("0.00"))
        if calculated_total.quantize(Decimal("0.01")) != payload.total_amount.quantize(Decimal("0.01")):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Order total does not match item totals")
        order = RestaurantOrder(
            id=payload.id, customer_name=payload.customer_name, delivery_address=payload.delivery_address,
            total_amount=payload.total_amount, currency=payload.currency.upper(), status=OrderStatus.received.value,
        )
        order.items = [OrderItem(**item.model_dump()) for item in payload.items]
        order.status_history = [OrderStatusHistory(status=OrderStatus.received.value)]
        session.add(order)
        session.commit()
        session.refresh(order)
        return order

    @app.get(
        f"{API_PREFIX}/restaurant/orders", response_model=list[OrderResponse],
        tags=["Restaurant orders"], dependencies=[Depends(require_restaurant_key)],
    )
    def list_orders(session: Session = Depends(get_session)):
        return session.scalars(select(RestaurantOrder).order_by(RestaurantOrder.created_at.desc())).unique().all()

    @app.get(
        f"{API_PREFIX}/restaurant/orders/{{order_id}}", response_model=OrderResponse,
        tags=["Restaurant orders"], dependencies=[Depends(require_restaurant_key)],
    )
    def get_order(order_id: str, session: Session = Depends(get_session)):
        order = session.get(RestaurantOrder, order_id)
        if not order:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Restaurant order not found")
        return order

    @app.patch(
        f"{API_PREFIX}/restaurant/orders/{{order_id}}/status", response_model=OrderResponse,
        tags=["Restaurant orders"], dependencies=[Depends(require_restaurant_key)],
    )
    def update_order_status(order_id: str, payload: OrderStatusUpdate, session: Session = Depends(get_session)):
        order = session.get(RestaurantOrder, order_id)
        if not order:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Restaurant order not found")
        current_index = ORDER_FLOW.index(order.status)
        expected = ORDER_FLOW[current_index + 1] if current_index + 1 < len(ORDER_FLOW) else None
        if payload.status.value != expected:
            detail = f"Invalid transition from {order.status}; expected {expected}" if expected else "Delivered orders are final"
            raise HTTPException(status.HTTP_409_CONFLICT, detail)
        order.status = payload.status.value
        order.updated_at = datetime.now(timezone.utc)
        order.status_history.append(OrderStatusHistory(status=payload.status.value))
        session.commit()
        session.refresh(order)
        return order

    @app.get(
        f"{API_PREFIX}/restaurant/orders/{{order_id}}/history", response_model=list[OrderStatusRecord],
        tags=["Restaurant orders"], dependencies=[Depends(require_restaurant_key)],
    )
    def get_order_history(order_id: str, session: Session = Depends(get_session)):
        if not session.get(RestaurantOrder, order_id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Restaurant order not found")
        return session.scalars(
            select(OrderStatusHistory).where(OrderStatusHistory.order_id == order_id)
            .order_by(OrderStatusHistory.created_at)
        ).all()

    @app.get(
        f"{API_PREFIX}/exchanges", response_model=list[ExchangeResponse], tags=["Exchange history"],
        dependencies=[Depends(require_either_key)],
    )
    def list_exchanges(limit: int = 100, session: Session = Depends(get_session)):
        if not 1 <= limit <= 500:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "limit must be between 1 and 500")
        return session.scalars(select(ExchangeLog).order_by(ExchangeLog.created_at.desc()).limit(limit)).all()

    return app


app = create_app()
