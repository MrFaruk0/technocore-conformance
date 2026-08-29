"""Small HTTP transport; conformance assertions remain outside this module."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin

import httpx

from .models import ConformanceError, Target


@dataclass(slots=True)
class TechnocoreClient:
    target: Target
    timeout_seconds: float = 10.0
    _client: httpx.Client = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._client = httpx.Client(base_url=self.target.base_url, timeout=self.timeout_seconds)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> TechnocoreClient:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def get(
        self, path: str, *, params: dict[str, str | int | float] | None = None
    ) -> httpx.Response:
        self._require_path(path)
        try:
            return self._client.get(path, params=params)
        except httpx.HTTPError as error:
            raise ConformanceError(f"GET {self.url_for(path)} failed: {error}") from error

    def post_json(self, path: str, payload: dict[str, Any]) -> httpx.Response:
        """POST a JSON object through the same target-scoped transport."""
        self._require_path(path)
        try:
            return self._client.post(path, json=payload)
        except httpx.HTTPError as error:
            raise ConformanceError(f"POST {self.url_for(path)} failed: {error}") from error

    def get_json(self, path: str) -> dict[str, Any]:
        response = self.get(path)
        try:
            return response.json()
        except ValueError as error:
            raise ConformanceError(f"GET {self.url_for(path)} did not return JSON") from error

    def url_for(self, path: str) -> str:
        self._require_path(path)
        return urljoin(f"{self.target.base_url.rstrip('/')}/", path.lstrip("/"))

    @staticmethod
    def _require_path(path: str) -> None:
        if not path.startswith("/"):
            raise ValueError("paths must start with /")
