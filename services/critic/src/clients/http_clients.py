"""Async HTTP clients for optional CriticJudge and M13 trace collector."""

from __future__ import annotations

from typing import Any

import httpx

from services.critic.src.clients.protocols import (
    CriticClientTimeoutError,
    CriticClientTransportError,
)
from shared.schemas import TraceRecord


class HttpCriticJudgeClient:
    """Async HTTP client for optional critic judge endpoint."""

    def __init__(
        self,
        base_url: str,
        default_timeout_s: float = 8.0,
        api_key: str | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._default_timeout_s = default_timeout_s
        self._api_key = api_key

    async def verify_claim(
        self,
        claim: str,
        evidence_prompt_block: str,
        evidence_ids: list[str],
        *,
        timeout_s: float | None = None,
    ) -> str | dict[str, Any]:
        if not self._base_url:
            raise CriticClientTransportError("CRITIC_JUDGE_URL is not configured")
        timeout = timeout_s if timeout_s is not None else self._default_timeout_s
        headers: dict[str, str] = {}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        payload = {
            "claim": claim,
            "evidence_prompt_block": evidence_prompt_block,
            "evidence_ids": evidence_ids,
        }
        try:
            async with httpx.AsyncClient(base_url=self._base_url, timeout=timeout) as client:
                resp = await client.post("/judge", json=payload, headers=headers)
                resp.raise_for_status()
                data: str | dict[str, Any] = resp.json()
                return data
        except httpx.TimeoutException as exc:
            raise CriticClientTimeoutError(f"Judge timed out after {timeout}s") from exc
        except httpx.HTTPError as exc:
            raise CriticClientTransportError(f"Judge HTTP error: {exc}") from exc


class HttpM13Client:
    """Async HTTP client for M13 POST /trace."""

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
            raise CriticClientTimeoutError(f"M13 trace timed out after {timeout}s") from exc
        except httpx.HTTPError as exc:
            raise CriticClientTransportError(f"M13 trace HTTP error: {exc}") from exc
