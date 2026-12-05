"""Async HTTP clients talking to M6, M7, M9, M11, M12, and M13."""

from __future__ import annotations

from typing import Any

import httpx

from services.orchestrator.src.clients.protocols import (
    ClientTimeoutError,
    ClientTransportError,
)
from shared.schemas import (
    ApprovalCheckRequest,
    ApprovalCheckResponse,
    ChallengeCheckRequest,
    ChallengeCheckResponse,
    EvidenceItem,
    IdeaCard,
    InputRailRequest,
    InputRailResponse,
    TraceRecord,
    TrendGrowthRequest,
    TrendGrowthResponse,
    U8ChallengeRequest,
    U8ChallengeResponse,
    ValidateScoresRequest,
    ValidateScoresResponse,
    Verdict,
    VerdictRequest,
    WhatIfRequest,
)


async def _post_json(
    base_url: str,
    path: str,
    payload: dict[str, Any],
    *,
    timeout: float,
    label: str,
) -> Any:
    if not base_url:
        raise ClientTransportError(f"{label} base_url is not configured")
    try:
        async with httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=timeout) as client:
            resp = await client.post(path, json=payload)
            resp.raise_for_status()
            return resp.json()
    except httpx.TimeoutException as exc:
        raise ClientTimeoutError(f"{label} POST {path} timed out after {timeout}s") from exc
    except httpx.HTTPError as exc:
        raise ClientTransportError(f"{label} POST {path} HTTP error: {exc}") from exc


async def _get_json(
    base_url: str,
    path: str,
    params: dict[str, Any],
    *,
    timeout: float,
    label: str,
) -> Any:
    if not base_url:
        raise ClientTransportError(f"{label} base_url is not configured")
    try:
        async with httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=timeout) as client:
            resp = await client.get(path, params=params)
            resp.raise_for_status()
            return resp.json()
    except httpx.TimeoutException as exc:
        raise ClientTimeoutError(f"{label} GET {path} timed out after {timeout}s") from exc
    except httpx.HTTPError as exc:
        raise ClientTransportError(f"{label} GET {path} HTTP error: {exc}") from exc


class HttpM6Client:
    """Async HTTP client for M6 Knowledge Base."""

    def __init__(self, base_url: str, default_timeout_s: float = 5.0) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout_s = default_timeout_s

    async def search(
        self,
        query: str,
        filters: dict[str, Any] | None = None,
        *,
        timeout_s: float | None = None,
    ) -> list[EvidenceItem]:
        timeout = timeout_s if timeout_s is not None else self._timeout_s
        raw = await _post_json(
            self._base_url,
            "/search",
            {"query": query, "filters": filters or {}},
            timeout=timeout,
            label="M6",
        )
        items = raw.get("items", raw) if isinstance(raw, dict) else raw
        if not isinstance(items, list):
            raise ClientTransportError("M6 /search must return a list or {'items': [...]}")
        return [EvidenceItem.model_validate(item) for item in items]

    async def search_cards(
        self,
        query: str,
        filters: dict[str, Any] | None = None,
        *,
        timeout_s: float | None = None,
    ) -> list[IdeaCard]:
        timeout = timeout_s if timeout_s is not None else self._timeout_s
        try:
            allowed = {"source", "niche", "date_from", "date_to", "limit", "offset"}
            params: dict[str, Any] = {
                k: v for k, v in (filters or {}).items() if k in allowed and v is not None
            }
            params.setdefault("limit", 50)
            raw = await _get_json(
                self._base_url,
                "/cards",
                params,
                timeout=timeout,
                label="M6",
            )
        except ClientTransportError:
            return []
        cards = raw.get("cards", raw) if isinstance(raw, dict) else raw
        if not isinstance(cards, list):
            return []
        return [IdeaCard.model_validate(c) for c in cards]


class HttpM7Client:
    """Async HTTP client for M7 POST /trend-growth."""

    def __init__(self, base_url: str, default_timeout_s: float = 5.0) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout_s = default_timeout_s

    async def trend_growth(
        self,
        request: TrendGrowthRequest,
        *,
        timeout_s: float | None = None,
    ) -> TrendGrowthResponse:
        timeout = timeout_s if timeout_s is not None else self._timeout_s
        raw = await _post_json(
            self._base_url,
            "/trend-growth",
            request.model_dump(mode="json"),
            timeout=timeout,
            label="M7",
        )
        return TrendGrowthResponse.model_validate(raw)


class HttpM9Client:
    """Async HTTP client for M9 POST /validate-scores."""

    def __init__(self, base_url: str, default_timeout_s: float = 15.0) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout_s = default_timeout_s

    async def validate_scores(
        self,
        request: ValidateScoresRequest,
        *,
        timeout_s: float | None = None,
    ) -> ValidateScoresResponse:
        timeout = timeout_s if timeout_s is not None else self._timeout_s
        raw = await _post_json(
            self._base_url,
            "/validate-scores",
            request.model_dump(mode="json"),
            timeout=timeout,
            label="M9",
        )
        return ValidateScoresResponse.model_validate(raw)


class HttpM11Client:
    """Async HTTP client for M11 POST /verdict and POST /whatif."""

    def __init__(self, base_url: str, default_timeout_s: float = 5.0) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout_s = default_timeout_s

    async def compute_verdict(
        self,
        request: VerdictRequest,
        *,
        timeout_s: float | None = None,
    ) -> Verdict:
        timeout = timeout_s if timeout_s is not None else self._timeout_s
        raw = await _post_json(
            self._base_url,
            "/verdict",
            request.model_dump(mode="json"),
            timeout=timeout,
            label="M11",
        )
        return Verdict.model_validate(raw)

    async def compute_whatif(
        self,
        request: WhatIfRequest,
        *,
        timeout_s: float | None = None,
    ) -> Verdict:
        timeout = timeout_s if timeout_s is not None else self._timeout_s
        raw = await _post_json(
            self._base_url,
            "/whatif",
            request.model_dump(mode="json"),
            timeout=timeout,
            label="M11",
        )
        return Verdict.model_validate(raw)


class HttpM12Client:
    """Async HTTP client for M12 Critic & Guardrails endpoints."""

    def __init__(self, base_url: str, default_timeout_s: float = 5.0) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout_s = default_timeout_s

    async def check_input(
        self,
        request: InputRailRequest,
        *,
        timeout_s: float | None = None,
    ) -> InputRailResponse:
        timeout = timeout_s if timeout_s is not None else self._timeout_s
        raw = await _post_json(
            self._base_url,
            "/input-rail",
            request.model_dump(mode="json"),
            timeout=timeout,
            label="M12",
        )
        return InputRailResponse.model_validate(raw)

    async def check_approval(
        self,
        request: ApprovalCheckRequest,
        *,
        timeout_s: float | None = None,
    ) -> ApprovalCheckResponse:
        timeout = timeout_s if timeout_s is not None else self._timeout_s
        raw = await _post_json(
            self._base_url,
            "/approval-check",
            request.model_dump(mode="json"),
            timeout=timeout,
            label="M12",
        )
        return ApprovalCheckResponse.model_validate(raw)

    async def review_challenges(
        self,
        request: ChallengeCheckRequest,
        *,
        timeout_s: float | None = None,
    ) -> ChallengeCheckResponse:
        timeout = timeout_s if timeout_s is not None else self._timeout_s
        raw = await _post_json(
            self._base_url,
            "/challenge",
            request.model_dump(mode="json"),
            timeout=timeout,
            label="M12",
        )
        return ChallengeCheckResponse.model_validate(raw)

    async def challenge_claim(
        self,
        request: U8ChallengeRequest,
        *,
        timeout_s: float | None = None,
    ) -> U8ChallengeResponse:
        timeout = timeout_s if timeout_s is not None else self._timeout_s
        raw = await _post_json(
            self._base_url,
            "/challenge-claim",
            request.model_dump(mode="json"),
            timeout=timeout,
            label="M12",
        )
        return U8ChallengeResponse.model_validate(raw)


class HttpM13Client:
    """Async HTTP client for M13 POST /trace."""

    def __init__(self, base_url: str, default_timeout_s: float = 3.0) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout_s = default_timeout_s

    async def trace(
        self,
        record: TraceRecord,
        *,
        timeout_s: float | None = None,
    ) -> None:
        timeout = timeout_s if timeout_s is not None else self._timeout_s
        await _post_json(
            self._base_url,
            "/trace",
            record.model_dump(mode="json"),
            timeout=timeout,
            label="M13",
        )
