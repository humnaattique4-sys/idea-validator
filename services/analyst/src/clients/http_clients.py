"""Async HTTP clients for M6 Knowledge Base and M13 AgenticOps."""

from __future__ import annotations

from typing import Any

import httpx

from services.analyst.src.clients.protocols import (
    AnalystClientTimeoutError,
    AnalystClientTransportError,
)
from shared.schemas import IdeaCard, TraceRecord


class HttpM6Client:
    """Async HTTP client fetching IdeaCards from M6."""

    def __init__(self, base_url: str, default_timeout_s: float = 5.0) -> None:
        self._base_url = base_url.rstrip("/")
        self._default_timeout_s = default_timeout_s

    async def fetch_cards(
        self,
        query: str = "*",
        filters: dict[str, Any] | None = None,
        *,
        timeout_s: float | None = None,
    ) -> list[IdeaCard]:
        timeout = timeout_s if timeout_s is not None else self._default_timeout_s
        payload = {"query": query, "filters": filters or {}}
        try:
            async with httpx.AsyncClient(base_url=self._base_url, timeout=timeout) as client:
                resp = await client.post("/search", json=payload)
                resp.raise_for_status()
                raw = resp.json()
        except httpx.TimeoutException as exc:
            raise AnalystClientTimeoutError(f"M6 card fetch timed out after {timeout}s") from exc
        except httpx.HTTPError as exc:
            raise AnalystClientTransportError(f"M6 card fetch HTTP error: {exc}") from exc

        items = raw.get("cards", raw.get("items", raw)) if isinstance(raw, dict) else raw
        if not isinstance(items, list):
            raise AnalystClientTransportError("M6 response must contain a list of IdeaCards")
        return [IdeaCard.model_validate(item) for item in items]


class HttpM13Client:
    """Async HTTP client emitting TraceRecords to M13."""

    def __init__(self, base_url: str, default_timeout_s: float = 3.0) -> None:
        self._base_url = base_url.rstrip("/")
        self._default_timeout_s = default_timeout_s

    async def trace(
        self,
        record: TraceRecord,
        *,
        timeout_s: float | None = None,
    ) -> None:
        timeout = timeout_s if timeout_s is not None else self._default_timeout_s
        try:
            async with httpx.AsyncClient(base_url=self._base_url, timeout=timeout) as client:
                resp = await client.post("/trace", json=record.model_dump(mode="json"))
                resp.raise_for_status()
        except httpx.TimeoutException as exc:
            raise AnalystClientTimeoutError(f"M13 trace timed out after {timeout}s") from exc
        except httpx.HTTPError as exc:
            raise AnalystClientTransportError(f"M13 trace HTTP error: {exc}") from exc
