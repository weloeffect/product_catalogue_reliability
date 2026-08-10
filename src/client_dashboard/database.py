"""SQLite setup for the standalone dashboard."""

from __future__ import annotations

import os
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from .models import Base

DEFAULT_DATABASE_URL = "sqlite:///./data/client_integrations.db"


def dashboard_database_url() -> str:
    return os.getenv("CLIENT_DASHBOARD_DATABASE_URL", DEFAULT_DATABASE_URL)


def create_dashboard_database(database_url: str | None = None):
    database_url = database_url or dashboard_database_url()
    if database_url.startswith("sqlite:///") and ":memory:" not in database_url:
        Path(database_url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(
        database_url,
        connect_args={"check_same_thread": False} if database_url.startswith("sqlite") else {},
    )
    Base.metadata.create_all(engine)
    return engine, sessionmaker(bind=engine, expire_on_commit=False)
