"""HTTP client for M5 Tool Layer (the ONLY exit to the internet for M4 Scouts)."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)


class M5FetchError(Exception):
    """Raised when M5 refuses or fails a fetch after retries."""


class M5ToolsClient:
    """Routes all scout requests exclusively through M5 POST /fetch."""

    def __init__(
        self,
        tools_url: str,
        *,
        timeout_s: float = 20.0,
        rate_limit_backoff_s: float = 2.5,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = tools_url.rstrip("/")
        self._timeout_s = timeout_s
        self._backoff_s = rate_limit_backoff_s
        self._transport = transport

    async def health(self) -> bool:
        try:
            async with httpx.AsyncClient(
                base_url=self._base_url, timeout=3.0, transport=self._transport
            ) as client:
                resp = await client.get("/health")
                return resp.status_code == 200
        except (httpx.HTTPError, TimeoutError):
            return False

    async def fetch(
        self,
        *,
        url: str,
        run_id: str,
        purpose: str = "scout",
        method: str = "GET",
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        auth_source: str | None = None,
        max_rate_retries: int = 3,
    ) -> dict[str, Any]:
        payload = {
            "url": url,
            "run_id": run_id,
            "purpose": purpose,
            "method": method,
            "params": params,
            "json_body": json_body,
            "auth_source": auth_source,
        }
        for attempt in range(max_rate_retries + 1):
            try:
                async with httpx.AsyncClient(
                    base_url=self._base_url,
                    timeout=self._timeout_s,
                    transport=self._transport,
                ) as client:
                    resp = await client.post("/fetch", json=payload)
                    if resp.status_code == 429 and attempt < max_rate_retries:
                        detail = resp.text.lower()
                        if "budget" in detail:
                            raise M5FetchError(f"Budget exceeded: {resp.text}")
                        wait_s = self._backoff_s * (attempt + 1)
                        logger.info("M5 rate-limited (%s), sleeping %.1fs", url, wait_s)
                        await asyncio.sleep(wait_s)
                        continue
                    resp.raise_for_status()
                    data: dict[str, Any] = resp.json()
                    return data
            except M5FetchError:
                raise
            except (httpx.HTTPError, TimeoutError) as exc:
                if attempt == max_rate_retries:
                    raise M5FetchError(f"M5 fetch failed for {url}: {exc}") from exc
                await asyncio.sleep(self._backoff_s)
        raise M5FetchError(f"M5 fetch exhausted retries for {url}")
