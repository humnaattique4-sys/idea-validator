"""Unit tests for M9 OpenAI-compatible hosted scorer mode (no network)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from rubrics.loader import RubricLoader, RubricSpec
from services.validators.src.clients import (
    ClientTimeoutError,
    ClientTransportError,
    HttpHostedModelClient,
    HttpM10Client,
)
from shared.schemas import DimensionName, DimensionScore, EvidenceItem, IdeaCard, StudentProfile

_REAL_ASYNC_CLIENT = httpx.AsyncClient


def _patch_httpx(monkeypatch: pytest.MonkeyPatch, handler: Any) -> None:
    def factory(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        kwargs["transport"] = httpx.MockTransport(handler)
        return _REAL_ASYNC_CLIENT(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", factory)


def _sample_rubric() -> RubricSpec:
    repo_root = Path(__file__).resolve().parents[3]
    return RubricLoader(rubrics_dir=repo_root / "rubrics").load(DimensionName.FEASIBILITY)


def _sample_idea() -> IdeaCard:
    return IdeaCard(
        id="card_idea_1",
        name="InvoiceSync",
        summary="Automated CSV reconciliation for clinics using Python and FastAPI.",
        problem="Manual exports fail weekly.",
        customer="Clinic admins",
        niche_tags=["devtools", "healthcare"],
        stage="unknown",
        funding_usd=None,
        source="hackernews",
        url="https://news.ycombinator.com/item?id=555",
        published_at="2026-10-01",
        fetched_at="2026-11-10",
        text="FastAPI and Python automated invoice sync tool.",
    )


def _sample_evidence() -> list[EvidenceItem]:
    return [
        EvidenceItem(
            evidence_id="card_hn_1#c0",
            card_id="card_hn_1",
            quote="Manual CSV exports fail weekly for clinics.",
            source="hackernews",
            url="https://news.ycombinator.com/item?id=555",
            retrieved_at="2026-11-10T10:00:00Z",
        )
    ]


def _sample_profile() -> StudentProfile:
    return StudentProfile.model_validate(
        {
            "user_id": "u_12",
            "skills": ["python", "fastapi"],
            "hours_per_week": 10,
            "weeks_available": 12,
            "team_size": 2,
            "compute": "laptop",
            "goal": "portfolio",
            "interests": ["devtools"],
        }
    )


def test_hosted_client_uses_openai_chat_completions_when_enabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        reply = {
            "score": 4,
            "confidence": 0.85,
            "evidence_ids": ["card_hn_1#c0"],
            "reason": "Fits student Python skills and weekly hours.",
        }
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": json.dumps(reply)}}]},
        )

    _patch_httpx(monkeypatch, handler)
    monkeypatch.setenv("HOSTED_MODEL_MODE", "openai")
    monkeypatch.setenv("HOSTED_MODEL_NAME", "llama-3.3-70b-versatile")

    rubric = _sample_rubric()
    client = HttpHostedModelClient("https://api.groq.com/openai/v1", api_key="groq-secret")
    out = asyncio.run(
        client.score(
            rubric,
            _sample_idea(),
            _sample_evidence(),
            features={"skill_overlap": 1.0},
            profile=_sample_profile(),
            prompt_context="<<<BEGIN_UNTRUSTED_EVIDENCE_DATA>>>\n[card_hn_1#c0] ...",
        )
    )

    assert seen["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert seen["auth"] == "Bearer groq-secret"
    assert seen["body"]["model"] == "llama-3.3-70b-versatile"
    assert "feasibility@v1" in seen["body"]["messages"][0]["content"]
    assert "card_hn_1#c0" in seen["body"]["messages"][1]["content"]
    assert isinstance(out, dict)
    validated = DimensionScore.model_validate(
        {
            **out,
            "dimension": rubric.dimension.value,
            "features": {"skill_overlap": 1.0},
            "rubric_version": rubric.version_string,
            "model": "llama-3.3-70b-versatile",
        }
    )
    assert validated.score == 4
    assert validated.evidence_ids == ["card_hn_1#c0"]


def test_m10_client_stays_on_score_even_in_openai_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        return httpx.Response(
            200,
            json={
                "score": 3,
                "confidence": 0.7,
                "evidence_ids": ["card_hn_1#c0"],
                "reason": "From M10 FastAPI service.",
            },
        )

    _patch_httpx(monkeypatch, handler)
    monkeypatch.setenv("HOSTED_MODEL_MODE", "openai")
    monkeypatch.setenv("HOSTED_MODEL_NAME", "llama-3.3-70b-versatile")

    client = HttpM10Client("http://scorer:8000")
    out = asyncio.run(client.score(_sample_rubric(), _sample_idea(), _sample_evidence()))
    assert seen["url"] == "http://scorer:8000/score"
    assert isinstance(out, dict)
    assert out["score"] == 3


def test_hosted_client_openai_wraps_timeout_and_http_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("HOSTED_MODEL_MODE", "openai")
    monkeypatch.setenv("HOSTED_MODEL_NAME", "llama-3.3-70b-versatile")
    client = HttpHostedModelClient("https://api.groq.com/openai/v1")

    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    _patch_httpx(monkeypatch, timeout_handler)
    with pytest.raises(ClientTimeoutError):
        asyncio.run(client.score(_sample_rubric(), _sample_idea(), _sample_evidence()))

    _patch_httpx(
        monkeypatch,
        lambda request: httpx.Response(500, json={"error": "boom"}, request=request),
    )
    with pytest.raises(ClientTransportError):
        asyncio.run(client.score(_sample_rubric(), _sample_idea(), _sample_evidence()))


def test_hosted_client_defaults_to_custom_score_endpoint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        return httpx.Response(
            200,
            json={
                "score": 4,
                "confidence": 0.8,
                "evidence_ids": ["card_hn_1#c0"],
                "reason": "Custom endpoint.",
            },
        )

    monkeypatch.delenv("HOSTED_MODEL_MODE", raising=False)
    _patch_httpx(monkeypatch, handler)

    client = HttpHostedModelClient("http://hosted:8080")
    out = asyncio.run(client.score(_sample_rubric(), _sample_idea(), _sample_evidence()))
    assert seen["url"] == "http://hosted:8080/score"
    assert isinstance(out, dict) and out["score"] == 4
