"""Async HTTP clients for M6, M7, M12, M13, and ideation model servers."""

from __future__ import annotations

import json
from typing import Any

import httpx
from pydantic import BaseModel

from prompts.loader import PromptSpec
from services.ideation.src.clients.protocols import (
    IdeationClientTimeoutError,
    IdeationClientTransportError,
)
from shared.hosted_openai import chat_json, openai_mode_enabled
from shared.schemas import (
    ApprovalCheckRequest,
    ApprovalCheckResponse,
    ChallengeCheckRequest,
    ChallengeCheckResponse,
    ClaimCheckRequest,
    ClaimCheckResponse,
    EvidenceItem,
    GapAnalystOutput,
    GapsListResponse,
    IdeaCard,
    IdeatorOutput,
    NicheGap,
    NichesListResponse,
    NicheSummary,
    SkepticOutput,
    TraceRecord,
)


class HttpM6Client:
    """Async HTTP client talking to M6 Knowledge Base."""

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
        raw = await self._post_search(query, filters, timeout_s)
        items = raw.get("cards", raw.get("items", raw)) if isinstance(raw, dict) else raw
        if not isinstance(items, list):
            raise IdeationClientTransportError("M6 /search cards response must be a list")
        return [IdeaCard.model_validate(item) for item in items]

    async def search_evidence(
        self,
        query: str,
        filters: dict[str, Any] | None = None,
        *,
        timeout_s: float | None = None,
    ) -> list[EvidenceItem]:
        raw = await self._post_search(query, filters, timeout_s)
        items = raw.get("items", raw) if isinstance(raw, dict) else raw
        if not isinstance(items, list):
            raise IdeationClientTransportError("M6 /search evidence response must be a list")
        return [EvidenceItem.model_validate(item) for item in items]

    async def _post_search(
        self, query: str, filters: dict[str, Any] | None, timeout_s: float | None
    ) -> Any:
        timeout = timeout_s if timeout_s is not None else self._default_timeout_s
        try:
            async with httpx.AsyncClient(base_url=self._base_url, timeout=timeout) as client:
                resp = await client.post("/search", json={"query": query, "filters": filters or {}})
                resp.raise_for_status()
                return resp.json()
        except httpx.TimeoutException as exc:
            raise IdeationClientTimeoutError(f"M6 timed out after {timeout}s") from exc
        except httpx.HTTPError as exc:
            raise IdeationClientTransportError(f"M6 HTTP error: {exc}") from exc


class HttpM7Client:
    """Async HTTP client talking to M7 Niche and Trend Analyst."""

    def __init__(self, base_url: str, default_timeout_s: float = 5.0) -> None:
        self._base_url = base_url.rstrip("/")
        self._default_timeout_s = default_timeout_s

    async def get_gaps(self, *, timeout_s: float | None = None) -> list[NicheGap]:
        timeout = timeout_s if timeout_s is not None else self._default_timeout_s
        try:
            async with httpx.AsyncClient(base_url=self._base_url, timeout=timeout) as client:
                resp = await client.get("/gaps")
                resp.raise_for_status()
                return GapsListResponse.model_validate(resp.json()).gaps
        except httpx.TimeoutException as exc:
            raise IdeationClientTimeoutError(f"M7 /gaps timed out after {timeout}s") from exc
        except httpx.HTTPError as exc:
            raise IdeationClientTransportError(f"M7 /gaps HTTP error: {exc}") from exc

    async def get_niches(self, *, timeout_s: float | None = None) -> list[NicheSummary]:
        timeout = timeout_s if timeout_s is not None else self._default_timeout_s
        try:
            async with httpx.AsyncClient(base_url=self._base_url, timeout=timeout) as client:
                resp = await client.get("/niches")
                resp.raise_for_status()
                return NichesListResponse.model_validate(resp.json()).niches
        except httpx.TimeoutException as exc:
            raise IdeationClientTimeoutError(f"M7 /niches timed out after {timeout}s") from exc
        except httpx.HTTPError as exc:
            raise IdeationClientTransportError(f"M7 /niches HTTP error: {exc}") from exc


class HttpM12Client:
    """Async HTTP client talking to M12 Critic and Guardrails."""

    def __init__(self, base_url: str, default_timeout_s: float = 5.0) -> None:
        self._base_url = base_url.rstrip("/")
        self._default_timeout_s = default_timeout_s

    async def check_claims(
        self, request: ClaimCheckRequest, *, timeout_s: float | None = None
    ) -> ClaimCheckResponse:
        raw = await self._post("/check", request.model_dump(mode="json"), timeout_s)
        return ClaimCheckResponse.model_validate(raw)

    async def review_challenges(
        self, request: ChallengeCheckRequest, *, timeout_s: float | None = None
    ) -> ChallengeCheckResponse:
        raw = await self._post("/challenge", request.model_dump(mode="json"), timeout_s)
        return ChallengeCheckResponse.model_validate(raw)

    async def check_approval(
        self, request: ApprovalCheckRequest, *, timeout_s: float | None = None
    ) -> ApprovalCheckResponse:
        raw = await self._post("/approval-check", request.model_dump(mode="json"), timeout_s)
        return ApprovalCheckResponse.model_validate(raw)

    async def _post(
        self, path: str, body: dict[str, Any], timeout_s: float | None
    ) -> Any:
        timeout = timeout_s if timeout_s is not None else self._default_timeout_s
        try:
            async with httpx.AsyncClient(base_url=self._base_url, timeout=timeout) as client:
                resp = await client.post(path, json=body)
                resp.raise_for_status()
                return resp.json()
        except httpx.TimeoutException as exc:
            raise IdeationClientTimeoutError(f"M12 {path} timed out after {timeout}s") from exc
        except httpx.HTTPError as exc:
            raise IdeationClientTransportError(f"M12 {path} HTTP error: {exc}") from exc


class HttpM13Client:
    """Async HTTP client emitting TraceRecords to M13."""

    def __init__(self, base_url: str, default_timeout_s: float = 3.0) -> None:
        self._base_url = base_url.rstrip("/")
        self._default_timeout_s = default_timeout_s

    async def trace(self, record: TraceRecord, *, timeout_s: float | None = None) -> None:
        timeout = timeout_s if timeout_s is not None else self._default_timeout_s
        try:
            async with httpx.AsyncClient(base_url=self._base_url, timeout=timeout) as client:
                resp = await client.post("/trace", json=record.model_dump(mode="json"))
                resp.raise_for_status()
        except httpx.TimeoutException as exc:
            raise IdeationClientTimeoutError(f"M13 /trace timed out after {timeout}s") from exc
        except httpx.HTTPError as exc:
            raise IdeationClientTransportError(f"M13 /trace HTTP error: {exc}") from exc


_IDEATION_OUTPUT_SCHEMAS: dict[str, type[BaseModel]] = {
    "ideator": IdeatorOutput,
    "gap_analyst": GapAnalystOutput,
    "skeptic": SkepticOutput,
}


def _build_ideation_messages(prompt: PromptSpec, payload: dict[str, Any]) -> list[dict[str, str]]:
    schema_cls = _IDEATION_OUTPUT_SCHEMAS.get(prompt.agent)
    schema_hint = ""
    if schema_cls is not None:
        schema_hint = (
            f"\n\nRequired JSON schema ({prompt.output_schema}):\n"
            f"{json.dumps(schema_cls.model_json_schema(), indent=2)}\n"
            "Return a single JSON object matching this schema with no markdown or extra keys."
        )
    system_content = f"{prompt.system_prompt.strip()}{schema_hint}"
    evidence_block = payload.get("evidence_block")
    structured = {k: v for k, v in payload.items() if k != "evidence_block"}
    parts = [
        f"PROMPT_VERSION: {prompt.version_string}",
        f"INPUT_JSON:\n{json.dumps(structured, indent=2)}",
    ]
    if isinstance(evidence_block, str) and evidence_block.strip():
        parts.append(f"EVIDENCE:\n{evidence_block}")
    return [
        {"role": "system", "content": system_content},
        {"role": "user", "content": "\n\n".join(parts)},
    ]


class HttpIdeationModelClient:
    """Async HTTP client for primary and fallback ideation LLM endpoints."""

    def __init__(
        self,
        base_url: str,
        default_timeout_s: float = 15.0,
        api_key: str | None = None,
        label: str = "IdeationModel",
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._default_timeout_s = default_timeout_s
        self._api_key = api_key
        self._label = label

    async def generate(
        self,
        prompt: PromptSpec,
        payload: dict[str, Any],
        *,
        timeout_s: float | None = None,
    ) -> str | dict[str, Any]:
        if not self._base_url:
            raise IdeationClientTransportError(f"{self._label} URL is not configured")
        timeout = timeout_s if timeout_s is not None else self._default_timeout_s
        if openai_mode_enabled():
            messages = _build_ideation_messages(prompt, payload)
            try:
                return await chat_json(self._base_url, self._api_key, messages, timeout_s=timeout)
            except httpx.TimeoutException as exc:
                raise IdeationClientTimeoutError(
                    f"{self._label} /chat/completions timed out after {timeout}s"
                ) from exc
            except (httpx.HTTPError, KeyError, IndexError, ValueError, RuntimeError) as exc:
                raise IdeationClientTransportError(
                    f"{self._label} /chat/completions HTTP error: {exc}"
                ) from exc
        headers: dict[str, str] = {}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        body = {
            "agent": prompt.agent,
            "prompt_version": prompt.version_string,
            "system_prompt": prompt.system_prompt,
            "payload": payload,
        }
        try:
            async with httpx.AsyncClient(base_url=self._base_url, timeout=timeout) as client:
                resp = await client.post("/generate", json=body, headers=headers)
                resp.raise_for_status()
                data: str | dict[str, Any] = resp.json()
                return data
        except httpx.TimeoutException as exc:
            raise IdeationClientTimeoutError(f"{self._label} timed out after {timeout}s") from exc
        except httpx.HTTPError as exc:
            raise IdeationClientTransportError(f"{self._label} HTTP error: {exc}") from exc
