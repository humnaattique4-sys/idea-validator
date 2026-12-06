"""Async M13 trace client with timeout and swallow-and-log on failure."""

from __future__ import annotations

import logging
import os

import httpx

from libs.schemas import TraceRecord

logger = logging.getLogger(__name__)


class AsyncTraceClient:
    """Fire-and-safe-emit client for M13 POST /trace. Never raises to callers."""

    def __init__(
        self,
        base_url: str | None = None,
        *,
        timeout_s: float = 2.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        resolved: str = base_url or os.getenv("M13_URL") or "http://agentops:8000"
        self._base_url = resolved.rstrip("/")
        self._timeout_s = timeout_s
        self._transport = transport

    async def emit(self, record: TraceRecord) -> bool:
        """Send a TraceRecord to M13 POST /trace, swallowing and logging any failure."""
        try:
            async with httpx.AsyncClient(
                base_url=self._base_url,
                timeout=self._timeout_s,
                transport=self._transport,
            ) as client:
                resp = await client.post("/trace", json=record.model_dump(mode="json"))
                resp.raise_for_status()
                return True
        except (httpx.HTTPError, TimeoutError, OSError) as exc:
            logger.warning(
                "Failed to emit trace run_id=%s step_id=%s to %s: %s",
                record.run_id,
                record.step_id,
                self._base_url,
                exc,
            )
            return False
