"""Unit tests for M12 OpenAI-compatible judge client mode (no network)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from services.critic.src.clients import (
    CriticClientTimeoutError,
    CriticClientTransportError,
    HttpCriticJudgeClient,
)
from services.critic.src.repositories import CriticConfigRepository
from services.critic.src.routes.critic import get_judge_client

_REAL_ASYNC_CLIENT = httpx.AsyncClient


def _patch_httpx(monkeypatch: pytest.MonkeyPatch, handler: Any) -> None:
    def factory(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        kwargs["transport"] = httpx.MockTransport(handler)
        return _REAL_ASYNC_CLIENT(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", factory)


def test_critic_judge_uses_openai_chat_completions_when_enabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        reply = {"supported": True, "reason": "Quote mentions weekly CSV failures."}
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": json.dumps(reply)}}]},
        )

    _patch_httpx(monkeypatch, handler)
    monkeypatch.setenv("HOSTED_MODEL_MODE", "openai")
    monkeypatch.setenv("HOSTED_MODEL_NAME", "llama-3.3-70b-versatile")

    client = HttpCriticJudgeClient("https://api.groq.com/openai/v1", api_key="groq-secret")
    out = asyncio.run(
        client.verify_claim(
            "Manual CSV exports fail weekly.",
            "<<<BEGIN_UNTRUSTED_EVIDENCE_DATA>>>\n[card_hn_1#c0] Manual CSV exports fail weekly.",
            ["card_hn_1#c0"],
        )
    )

    assert seen["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert seen["auth"] == "Bearer groq-secret"
    assert seen["body"]["model"] == "llama-3.3-70b-versatile"
    assert "Manual CSV exports fail weekly." in seen["body"]["messages"][1]["content"]
    assert "card_hn_1#c0" in seen["body"]["messages"][1]["content"]
    assert out == {"supported": True, "reason": "Quote mentions weekly CSV failures."}


def test_critic_judge_openai_wraps_timeout_and_http_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("HOSTED_MODEL_MODE", "openai")
    monkeypatch.setenv("HOSTED_MODEL_NAME", "llama-3.3-70b-versatile")
    client = HttpCriticJudgeClient("https://api.groq.com/openai/v1")

    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    _patch_httpx(monkeypatch, timeout_handler)
    with pytest.raises(CriticClientTimeoutError):
        asyncio.run(client.verify_claim("c", "evidence", ["e1"]))

    _patch_httpx(
        monkeypatch,
        lambda request: httpx.Response(502, json={"error": "bad gateway"}, request=request),
    )
    with pytest.raises(CriticClientTransportError):
        asyncio.run(client.verify_claim("c", "evidence", ["e1"]))


def test_critic_judge_defaults_to_custom_judge_endpoint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        return httpx.Response(200, json={"supported": False, "reason": "Not found."})

    monkeypatch.delenv("HOSTED_MODEL_MODE", raising=False)
    _patch_httpx(monkeypatch, handler)

    client = HttpCriticJudgeClient("http://judge:8080")
    out = asyncio.run(client.verify_claim("claim", "block", ["e1"]))
    assert seen["url"] == "http://judge:8080/judge"
    assert out == {"supported": False, "reason": "Not found."}


def test_get_judge_client_falls_back_to_hosted_model_api_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo_root = Path(__file__).resolve().parents[3]
    monkeypatch.setenv("CRITIC_USE_MOCKS", "false")
    monkeypatch.setenv("CRITIC_JUDGE_URL", "https://api.groq.com/openai/v1")
    monkeypatch.delenv("CRITIC_JUDGE_API_KEY", raising=False)
    monkeypatch.setenv("HOSTED_MODEL_API_KEY", "shared-groq-key")

    repo = CriticConfigRepository(
        critic_config_path=repo_root / "config" / "critic.yaml",
        budgets_config_path=repo_root / "config" / "budgets.yaml",
    )
    judge = get_judge_client(repo)
    assert isinstance(judge, HttpCriticJudgeClient)
    assert judge._api_key == "shared-groq-key"  # noqa: SLF001
