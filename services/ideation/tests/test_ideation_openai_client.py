"""Unit tests for M8 OpenAI-compatible ideation model client mode (no network)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from prompts.loader import PromptLoader, PromptSpec
from services.ideation.src.clients import (
    HttpIdeationModelClient,
    IdeationClientTimeoutError,
    IdeationClientTransportError,
)
from shared.schemas import IdeatorOutput

_REAL_ASYNC_CLIENT = httpx.AsyncClient


def _patch_httpx(monkeypatch: pytest.MonkeyPatch, handler: Any) -> None:
    def factory(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        kwargs["transport"] = httpx.MockTransport(handler)
        return _REAL_ASYNC_CLIENT(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", factory)


def _ideator_prompt() -> PromptSpec:
    repo_root = Path(__file__).resolve().parents[3]
    return PromptLoader(prompts_dir=repo_root / "prompts").load("ideator")


def _sample_payload() -> dict[str, Any]:
    return {
        "round_num": 1,
        "niche": "csv-export",
        "valid_evidence_ids": ["card_csv_1#c0"],
        "evidence_block": "<<<BEGIN_UNTRUSTED_EVIDENCE_DATA>>>\n[card_csv_1#c0] CSV fails.",
    }


def test_ideation_client_uses_openai_chat_completions_when_enabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        reply = {
            "ideas": [
                {
                    "idea_id": "idea_1",
                    "name": "ClinicCSVFix",
                    "summary": "Reliable clinic CSV validator.",
                    "problem": "Exports fail silently.",
                    "customer": "Small clinics",
                    "features": ["schema check"],
                    "niche_tags": ["csv-export"],
                    "estimated_hours": 40.0,
                    "evidence_ids": ["card_csv_1#c0"],
                }
            ]
        }
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": json.dumps(reply)}}]},
        )

    _patch_httpx(monkeypatch, handler)
    monkeypatch.setenv("HOSTED_MODEL_MODE", "openai")
    monkeypatch.setenv("HOSTED_MODEL_NAME", "llama-3.3-70b-versatile")

    client = HttpIdeationModelClient(
        "https://api.groq.com/openai/v1",
        api_key="groq-secret",
        label="PrimaryIdeationModel",
    )
    out = asyncio.run(client.generate(_ideator_prompt(), _sample_payload()))

    assert seen["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert seen["auth"] == "Bearer groq-secret"
    assert seen["body"]["model"] == "llama-3.3-70b-versatile"
    assert "IdeatorOutput" in seen["body"]["messages"][0]["content"]
    assert "<<<BEGIN_UNTRUSTED_EVIDENCE_DATA>>>" in seen["body"]["messages"][1]["content"]
    assert isinstance(out, dict)
    validated = IdeatorOutput.model_validate(out)
    assert validated.ideas[0].evidence_ids == ["card_csv_1#c0"]


def test_ideation_client_openai_wraps_timeout_and_http_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("HOSTED_MODEL_MODE", "openai")
    monkeypatch.setenv("HOSTED_MODEL_NAME", "llama-3.3-70b-versatile")
    client = HttpIdeationModelClient("https://api.groq.com/openai/v1")

    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    _patch_httpx(monkeypatch, timeout_handler)
    with pytest.raises(IdeationClientTimeoutError):
        asyncio.run(client.generate(_ideator_prompt(), _sample_payload()))

    _patch_httpx(
        monkeypatch,
        lambda request: httpx.Response(503, json={"error": "down"}, request=request),
    )
    with pytest.raises(IdeationClientTransportError):
        asyncio.run(client.generate(_ideator_prompt(), _sample_payload()))


def test_ideation_client_defaults_to_custom_generate_endpoint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        return httpx.Response(200, json={"ideas": []})

    monkeypatch.delenv("HOSTED_MODEL_MODE", raising=False)
    _patch_httpx(monkeypatch, handler)

    client = HttpIdeationModelClient("http://ideator-llm:8080")
    out = asyncio.run(client.generate(_ideator_prompt(), _sample_payload()))
    assert seen["url"] == "http://ideator-llm:8080/generate"
    assert out == {"ideas": []}
