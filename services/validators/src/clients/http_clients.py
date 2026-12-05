"""HTTP client implementations talking to M6, M10, Hosted fallback, and M13."""

from __future__ import annotations

from typing import Any

import httpx

from rubrics.loader import RubricSpec
from services.validators.src.clients.protocols import (
    ClientTimeoutError,
    ClientTransportError,
)
from shared.schemas import EvidenceItem, IdeaCard, StudentProfile, TraceRecord


class HttpM6Client:
    """Async HTTP client for M6 POST /search."""

    def __init__(self, base_url: str, default_timeout_s: float = 5.0) -> None:
        self._base_url = base_url.rstrip("/")
        self._default_timeout_s = default_timeout_s

    async def search(
        self,
        query: str,
        filters: dict[str, Any] | None = None,
        *,
        timeout_s: float | None = None,
    ) -> list[EvidenceItem]:
        timeout = timeout_s if timeout_s is not None else self._default_timeout_s
        payload = {"query": query, "filters": filters or {}}
        try:
            async with httpx.AsyncClient(base_url=self._base_url, timeout=timeout) as client:
                response = await client.post("/search", json=payload)
                response.raise_for_status()
                raw = response.json()
        except httpx.TimeoutException as exc:
            raise ClientTimeoutError(f"M6 search timed out after {timeout}s") from exc
        except httpx.HTTPError as exc:
            raise ClientTransportError(f"M6 search HTTP error: {exc}") from exc

        items = raw.get("items", raw) if isinstance(raw, dict) else raw
        if not isinstance(items, list):
            raise ClientTransportError(
                "M6 /search response must be a JSON list or {'items': [...]}"
            )
        return [EvidenceItem.model_validate(item) for item in items]


class _BaseHttpScorerClient:
    """Shared async HTTP scorer client for M10 and hosted fallback endpoints."""

    def __init__(
        self,
        base_url: str,
        default_timeout_s: float = 10.0,
        api_key: str | None = None,
        service_label: str = "M10",
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._default_timeout_s = default_timeout_s
        self._api_key = api_key
        self._service_label = service_label

    async def score(
        self,
        rubric: RubricSpec,
        idea: IdeaCard,
        evidence: list[EvidenceItem],
        *,
        features: dict[str, Any] | None = None,
        profile: StudentProfile | None = None,
        prompt_context: str | None = None,
        timeout_s: float | None = None,
    ) -> str | dict[str, Any]:
        if not self._base_url:
            raise ClientTransportError(f"{self._service_label} base_url is not configured")

        timeout = timeout_s if timeout_s is not None else self._default_timeout_s
        headers: dict[str, str] = {}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"

        payload: dict[str, Any] = {
            "rubric": rubric.model_dump(mode="json"),
            "rubric_version": rubric.version_string,
            "idea": idea.model_dump(mode="json"),
            "evidence": [item.model_dump(mode="json") for item in evidence],
            "features": features or {},
            "profile": profile.model_dump(mode="json") if profile else None,
            "prompt_context": prompt_context,
        }
        try:
            async with httpx.AsyncClient(base_url=self._base_url, timeout=timeout) as client:
                response = await client.post("/score", json=payload, headers=headers)
                response.raise_for_status()
                data: dict[str, Any] | str = response.json()
                return data
        except httpx.TimeoutException as exc:
            raise ClientTimeoutError(
                f"{self._service_label} /score timed out after {timeout}s"
            ) from exc
        except httpx.HTTPError as exc:
            raise ClientTransportError(f"{self._service_label} /score HTTP error: {exc}") from exc


class HttpM10Client(_BaseHttpScorerClient):
    """Async HTTP client for M10 POST /score."""

    def __init__(self, base_url: str, default_timeout_s: float = 10.0) -> None:
        super().__init__(
            base_url=base_url, default_timeout_s=default_timeout_s, service_label="M10"
        )


class HttpHostedModelClient(_BaseHttpScorerClient):
    """Async HTTP client for hosted fallback model endpoint."""

    def __init__(
        self,
        base_url: str,
        default_timeout_s: float = 15.0,
        api_key: str | None = None,
    ) -> None:
        super().__init__(
            base_url=base_url,
            default_timeout_s=default_timeout_s,
            api_key=api_key,
            service_label="HostedModel",
        )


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
                response = await client.post("/trace", json=record.model_dump(mode="json"))
                response.raise_for_status()
        except httpx.TimeoutException as exc:
            raise ClientTimeoutError(f"M13 trace timed out after {timeout}s") from exc
        except httpx.HTTPError as exc:
            raise ClientTransportError(f"M13 trace HTTP error: {exc}") from exc
