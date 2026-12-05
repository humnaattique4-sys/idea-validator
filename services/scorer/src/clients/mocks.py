"""Deterministic mocks for M10 LocalModelClient and HostedFallbackClient."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from shared.schemas import DimensionName, ScoreRequest

ScorerReplyBehavior = str | dict[str, Any] | Exception


class MockLocalModelClient:
    """Deterministic offline mock for M10 fine-tuned model."""

    def __init__(
        self,
        model_name: str = "scorer-lora@v1",
        responses: list[ScorerReplyBehavior] | None = None,
        custom_handler: Callable[[ScoreRequest, str], ScorerReplyBehavior] | None = None,
    ) -> None:
        self._model_name = model_name
        self._responses = list(responses or [])
        self._custom_handler = custom_handler
        self.calls: list[dict[str, Any]] = []

    async def score(
        self,
        request: ScoreRequest,
        *,
        prompt: str,
        timeout_s: float | None = None,
    ) -> str | dict[str, Any]:
        del timeout_s
        self.calls.append({"dimension": request.dimension.value, "prompt": prompt})
        if self._custom_handler is not None:
            out = self._custom_handler(request, prompt)
            if isinstance(out, Exception):
                raise out
            return out
        if self._responses:
            nxt = self._responses.pop(0)
            if isinstance(nxt, Exception):
                raise nxt
            return nxt
        return _default_score_payload(request, self._model_name)


class MockHostedFallbackClient(MockLocalModelClient):
    """Deterministic offline mock for hosted fallback model."""

    def __init__(
        self,
        model_name: str = "hosted-fallback@v1",
        responses: list[ScorerReplyBehavior] | None = None,
        custom_handler: Callable[[ScoreRequest, str], ScorerReplyBehavior] | None = None,
    ) -> None:
        super().__init__(
            model_name=model_name,
            responses=responses,
            custom_handler=custom_handler,
        )


def _default_score_payload(request: ScoreRequest, model_name: str) -> dict[str, Any]:
    ev_ids = [item.evidence_id for item in request.evidence[:2]]
    dim = request.dimension
    feats = request.features or {}
    if dim == DimensionName.DEMAND_PAIN:
        score = min(5.0, max(1.0, float(feats.get("n_sources", max(1, len(ev_ids))))))
    elif dim == DimensionName.FEASIBILITY:
        est = float(feats.get("estimated_hours", 100.0))
        avail = max(1.0, float(feats.get("available_hours", 200.0)))
        score = 4.2 if est <= avail else 1.5
    elif dim == DimensionName.RISK:
        flags = int(feats.get("legal_flag_count", 0)) + int(feats.get("safety_concern_count", 0))
        score = 1.0 if flags > 0 else 4.0
    else:
        score = 3.6 if ev_ids else 0.0
    cite_str = ", ".join(ev_ids) if ev_ids else "none"
    return {
        "dimension": dim.value,
        "score": round(score, 2),
        "confidence": 0.85 if ev_ids else 0.6,
        "evidence_ids": ev_ids,
        "features": feats,
        "reason": (
            f"Scored {dim.value} under {request.resolved_rubric_version} citing [{cite_str}]."
        ),
        "rubric_version": request.resolved_rubric_version,
        "model": model_name,
    }
