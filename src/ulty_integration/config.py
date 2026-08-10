"""Environment-backed configuration for the ULTY connector."""

from __future__ import annotations

from dataclasses import dataclass
import os


def _bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    return default if value is None else value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    store_base_url: str
    ulty_base_url: str
    store_api_key: str | None = None
    ulty_api_key: str | None = None
    store_auth_header: str = "Authorization"
    ulty_auth_header: str = "Authorization"
    products_path: str = "/products"
    inventory_path: str = "/inventory"
    ulty_products_path: str = "/products"
    ulty_stock_path: str = "/stock"
    state_database: str = "data/ulty_sync.db"
    timeout_seconds: float = 15.0
    max_retries: int = 3
    clamp_negative_stock: bool = False
    dry_run: bool = False

    @classmethod
    def from_env(cls) -> "Settings":
        store_url = os.getenv("STORE_API_BASE_URL")
        ulty_url = os.getenv("ULTY_API_BASE_URL")
        if not store_url or not ulty_url:
            raise ValueError("STORE_API_BASE_URL and ULTY_API_BASE_URL are required")
        return cls(
            store_base_url=store_url.rstrip("/"),
            ulty_base_url=ulty_url.rstrip("/"),
            store_api_key=os.getenv("STORE_API_KEY"),
            ulty_api_key=os.getenv("ULTY_API_KEY"),
            store_auth_header=os.getenv("STORE_API_AUTH_HEADER", "Authorization"),
            ulty_auth_header=os.getenv("ULTY_API_AUTH_HEADER", "Authorization"),
            products_path=os.getenv("STORE_PRODUCTS_PATH", "/products"),
            inventory_path=os.getenv("STORE_INVENTORY_PATH", "/inventory"),
            ulty_products_path=os.getenv("ULTY_PRODUCTS_PATH", "/products"),
            ulty_stock_path=os.getenv("ULTY_STOCK_PATH", "/stock"),
            state_database=os.getenv("ULTY_STATE_DATABASE", "data/ulty_sync.db"),
            timeout_seconds=float(os.getenv("ULTY_REQUEST_TIMEOUT", "15")),
            max_retries=int(os.getenv("ULTY_MAX_RETRIES", "3")),
            clamp_negative_stock=_bool("ULTY_CLAMP_NEGATIVE_STOCK", False),
            dry_run=_bool("ULTY_DRY_RUN", False),
        )

    @staticmethod
    def auth_headers(api_key: str | None, header: str) -> dict[str, str]:
        if not api_key:
            return {}
        value = api_key if header.lower() != "authorization" or api_key.lower().startswith("bearer ") else f"Bearer {api_key}"
        return {header: value}
