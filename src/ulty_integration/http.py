"""HTTP adapters for the store and ULTY APIs."""

from __future__ import annotations

import time
from typing import Any

import httpx


class ApiError(RuntimeError):
    pass


class JsonApiClient:
    def __init__(self, base_url: str, headers: dict[str, str], timeout: float, max_retries: int):
        self.base_url = base_url.rstrip("/")
        self.headers = headers
        self.timeout = timeout
        self.max_retries = max_retries

    def request(self, method: str, path: str, *, json: Any = None) -> Any:
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                with httpx.Client(base_url=self.base_url, headers=self.headers, timeout=self.timeout) as client:
                    response = client.request(method, path, json=json)
                if response.status_code == 429 or response.status_code >= 500:
                    raise ApiError(f"HTTP {response.status_code}: {response.text[:500]}")
                response.raise_for_status()
                return response.json() if response.content else None
            except (httpx.HTTPError, ApiError) as exc:
                last_error = exc
                if attempt >= self.max_retries:
                    break
                time.sleep(min(2 ** attempt, 8))
        raise ApiError(f"{method.upper()} {path} failed after {self.max_retries + 1} attempts: {last_error}")

    def get_collection(self, path: str) -> list[dict[str, Any]]:
        payload = self.request("GET", path)
        if isinstance(payload, list):
            return payload
        if isinstance(payload, dict):
            for key in ("items", "data", "results"):
                if isinstance(payload.get(key), list):
                    return payload[key]
        raise ApiError(f"GET {path} did not return a collection")

    def upsert(self, path: str, key: str, payload: dict[str, Any]) -> None:
        self.request("PUT", f"{path.rstrip('/')}/{key}", json=payload)
