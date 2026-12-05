"""Tests for the OpenAI-compatible hosted helper (no network)."""

import asyncio
import json
from typing import Any

import httpx
import pytest

from shared import hosted_openai


def _patch_client(monkeypatch: pytest.MonkeyPatch, handler: Any) -> None:
    real = httpx.AsyncClient

    def factory(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        kwargs["transport"] = httpx.MockTransport(handler)
        return real(*args, **kwargs)

    monkeypatch.setattr(hosted_openai.httpx, "AsyncClient", factory)


def _reply(content: str) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


def test_mode_switch_defaults_to_custom(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("HOSTED_MODEL_MODE", raising=False)
    assert hosted_openai.openai_mode_enabled() is False
    monkeypatch.setenv("HOSTED_MODEL_MODE", "OpenAI")
    assert hosted_openai.openai_mode_enabled() is True


def test_posts_chat_completions_and_parses_fenced_json(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return _reply(
            '```json\n{"score": 3, "confidence": 0.7, "evidence_ids": [], "reason": "x"}\n```'
        )

    _patch_client(monkeypatch, handler)
    monkeypatch.setenv("HOSTED_MODEL_NAME", "test-model")
    out = asyncio.run(
        hosted_openai.chat_json(
            "https://api.example.com/openai/v1/",
            "secret",
            [{"role": "user", "content": "hi"}],
            timeout_s=5,
        )
    )
    assert out == {"score": 3, "confidence": 0.7, "evidence_ids": [], "reason": "x"}
    assert seen["url"] == "https://api.example.com/openai/v1/chat/completions"
    assert seen["auth"] == "Bearer secret" and seen["body"]["model"] == "test-model"


def test_non_json_reply_is_returned_as_text(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_client(monkeypatch, lambda request: _reply("sorry, I cannot"))
    monkeypatch.setenv("HOSTED_MODEL_NAME", "m")
    out = asyncio.run(hosted_openai.chat_json("https://x.test", None, [], timeout_s=5))
    assert out == "sorry, I cannot"


def test_missing_model_name_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("HOSTED_MODEL_NAME", raising=False)
    with pytest.raises(RuntimeError):
        asyncio.run(hosted_openai.chat_json("https://x.test", None, [], timeout_s=5))
