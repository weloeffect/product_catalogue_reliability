"""Environment-backed simulator configuration."""

from __future__ import annotations

from dataclasses import dataclass
import os


@dataclass(frozen=True)
class Settings:
    database_url: str = "sqlite:///./data/integration.db"
    restaurant_api_key: str = "restaurant-demo-key"
    marketplace_api_key: str = "marketplace-demo-key"
    api_base_url: str = "http://api:8000"
    request_timeout_seconds: float = 5.0

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            database_url=os.getenv("INTEGRATION_DATABASE_URL", cls.database_url),
            restaurant_api_key=os.getenv("RESTAURANT_API_KEY", cls.restaurant_api_key),
            marketplace_api_key=os.getenv("MARKETPLACE_API_KEY", cls.marketplace_api_key),
            api_base_url=os.getenv("INTEGRATION_API_BASE_URL", cls.api_base_url).rstrip("/"),
            request_timeout_seconds=float(os.getenv("INTEGRATION_REQUEST_TIMEOUT", cls.request_timeout_seconds)),
        )
