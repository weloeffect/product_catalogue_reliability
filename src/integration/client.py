"""Synchronous HTTP transport with persistent exchange auditing."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx
from fastapi.encoders import jsonable_encoder
from sqlalchemy.orm import Session

from .models import ExchangeLog


@dataclass
class IntegrationResponse:
    status_code: int
    body: dict | list | None
    error: str | None = None

    @property
    def is_success(self) -> bool:
        return 200 <= self.status_code < 300


class HttpIntegrationClient:
    def __init__(self, base_url: str, timeout: float):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def request(self, method: str, path: str, *, headers: dict[str, str], json: Any) -> IntegrationResponse:
        try:
            with httpx.Client(base_url=self.base_url, timeout=self.timeout) as client:
                response = client.request(method, path, headers=headers, json=jsonable_encoder(json))
            try:
                body = response.json()
            except ValueError:
                body = {"detail": response.text} if response.text else None
            error = None if response.is_success else _error_message(body, response.status_code)
            return IntegrationResponse(response.status_code, body, error)
        except httpx.HTTPError as exc:
            return IntegrationResponse(502, None, f"Integration request failed: {exc}")


def _error_message(body: Any, status_code: int) -> str:
    if isinstance(body, dict) and body.get("detail"):
        return str(body["detail"])
    return f"Integration returned HTTP {status_code}"


def audited_request(
    session: Session,
    client,
    *,
    direction: str,
    method: str,
    path: str,
    entity_id: str | None,
    headers: dict[str, str],
    payload: Any,
) -> IntegrationResponse:
    encoded_payload = jsonable_encoder(payload)
    response = client.request(method, path, headers=headers, json=encoded_payload)
    session.add(ExchangeLog(
        direction=direction,
        method=method.upper(),
        endpoint=path,
        entity_id=entity_id,
        request_json=encoded_payload,
        response_json=response.body,
        status_code=response.status_code,
        success=response.is_success,
        error=response.error,
    ))
    session.commit()
    return response
