"""Dedicated internal API for the read-only ULTY monitoring dashboard."""

from __future__ import annotations

from fastapi import Depends, FastAPI, HTTPException, Query, Security, status
from fastapi.security import APIKeyHeader

from .config import DashboardSettings
from .repository import DashboardRepository

api_key_header = APIKeyHeader(name="X-Dashboard-API-Key", auto_error=False, scheme_name="DashboardApiKey")


def create_app(settings: DashboardSettings | None = None) -> FastAPI:
    settings = settings or DashboardSettings.from_env()
    repository = DashboardRepository(settings.database_path)
    app = FastAPI(title="ULTY Integration Monitoring API", version="1.0.0")
    app.state.repository = repository

    def authorize(key: str | None = Security(api_key_header)) -> None:
        if key != settings.api_key:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid dashboard API key")

    auth = [Depends(authorize)]

    @app.get("/health", tags=["System"])
    def health():
        return {"status": "ok"}

    @app.get("/dashboard/summary", tags=["Dashboard"], dependencies=auth)
    def summary():
        return repository.summary()

    @app.get("/dashboard/synchronizations", tags=["Dashboard"], dependencies=auth)
    def synchronizations(status_filter: str | None = Query(default=None, alias="status"), limit: int = Query(100, ge=1, le=500)):
        return repository.runs(status=status_filter, limit=limit)

    @app.get("/dashboard/synchronizations/{sync_id}", tags=["Dashboard"], dependencies=auth)
    def synchronization(sync_id: str):
        result = repository.run(sync_id)
        if not result:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Synchronization not found")
        return result

    @app.get("/dashboard/mappings", tags=["Dashboard"], dependencies=auth)
    def mappings(q: str | None = None, mapping_status: str | None = None, limit: int = Query(500, ge=1, le=1000)):
        return repository.mappings(query=q, status=mapping_status, limit=limit)

    @app.get("/dashboard/products/issues", tags=["Dashboard"], dependencies=auth)
    def product_issues(code: str | None = None, limit: int = Query(500, ge=1, le=1000)):
        return repository.product_issues(code=code, limit=limit)

    @app.get("/dashboard/stock/issues", tags=["Dashboard"], dependencies=auth)
    def stock_issues(code: str | None = None, limit: int = Query(500, ge=1, le=1000)):
        return repository.stock_issues(code=code, limit=limit)

    @app.get("/dashboard/errors", tags=["Dashboard"], dependencies=auth)
    def errors(limit: int = Query(500, ge=1, le=1000)):
        return repository.technical_errors(limit=limit)

    return app


app = create_app()
