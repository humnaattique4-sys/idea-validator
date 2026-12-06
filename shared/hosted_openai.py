"""OpenAI-compatible chat helper (Groq and similar), used when HOSTED_MODEL_MODE=openai.

Environment: HOSTED_MODEL_MODE=openai, HOSTED_MODEL_URL (for Groq: https://api.groq.com/openai/v1),
HOSTED_MODEL_NAME, HOSTED_MODEL_API_KEY. Keys are read from the environment only.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

import httpx

_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def openai_mode_enabled() -> bool:
    """True when the hosted model speaks the OpenAI /chat/completions format."""
    return os.getenv("HOSTED_MODEL_MODE", "").strip().lower() == "openai"


async def chat_json(
    base_url: str,
    api_key: str | None,
    messages: list[dict[str, str]],
    *,
    timeout_s: float,
) -> str | dict[str, Any]:
    """POST /chat/completions. Returns the reply parsed as a JSON object, else the raw text."""
    model = os.getenv("HOSTED_MODEL_NAME", "").strip()
    if not model:
        raise RuntimeError("HOSTED_MODEL_NAME is required when HOSTED_MODEL_MODE=openai")
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    payload = {"model": model, "messages": messages, "temperature": 0}
    async with httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=timeout_s) as client:
        response = await client.post("/chat/completions", json=payload, headers=headers)
        response.raise_for_status()
        content = str(response.json()["choices"][0]["message"]["content"])
    cleaned = _FENCE.sub("", content.strip()).strip()
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        return content
    return parsed if isinstance(parsed, dict) else content
