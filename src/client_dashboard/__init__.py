"""Client integration tracking dashboard domain."""

from .database import create_dashboard_database
from .repository import IntegrationRepository

__all__ = ["IntegrationRepository", "create_dashboard_database"]
