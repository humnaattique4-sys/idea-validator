"""M10 Scoring service: sanitizes evidence, validates JSON output, retries once, falls back."""

from __future__ import annotations

import json
import logging
from typing import Any

from pydantic import ValidationError

from services.scorer.src.clients import (
    ClientTimeoutError,
    ClientTransportError,
    HostedFallbackClient,
    LocalModelClient,
)
from services.scorer.src.repositories import MetricsRepository, ScorerConfig
from shared.guardrails.sanitizer import sanitize_evidence
from shared.schemas import DimensionScore, ScoreRequest

logger = logging.getLogger(__name__)


class ScorerInferenceError(RuntimeError):
    """Raised when both local model (with retry) and hosted fallback fail."""


class ScorerService:
    """Executes rubric-guided scoring with 1 retry and logged hosted fallback."""

    def __init__(
        self,
        *,
        config: ScorerConfig,
        metrics: MetricsRepository,
        local_model: LocalModelClient,
        fallback_model: HostedFallbackClient | None = None,
    ) -> None:
        self._config = config
        self._metrics = metrics
        self._local = local_model
        self._fallback = fallback_model

    async def score(self, request: ScoreRequest) -> DimensionScore:
        """Score a single dimension, retrying once on invalid output, then falling back."""
        self._metrics.inc("scorer_requests_total")
        sanitized = sanitize_evidence(
            request.evidence,
            strip_instruction_like_text=self._config.guardrails.strip_instruction_like_text,
            delimit_untrusted_data=self._config.guardrails.delimit_untrusted_data,
        )
        prompt = self._build_prompt(request, sanitized.prompt_block)
        valid_ids = {item.evidence_id for item in sanitized.items}

        attempts = 1 + self._config.model.max_retries
        last_error: str | None = None
        for attempt in range(attempts):
            parsed, err = await self._call_and_validate(
                client=self._local,
                request=request,
                prompt=prompt,
                default_model=self._config.model.model_name,
                valid_ids=valid_ids,
                timeout_s=self._config.model.timeout_s,
            )
            if parsed is not None:
                return parsed
            last_error = err
            if attempt + 1 < attempts:
                self._metrics.inc("scorer_retries_total")

        if self._fallback is not None:
            self._metrics.inc("scorer_fallbacks_total")
            logger.warning(
                "M10 local model '%s' failed after %d attempt(s) (%s); falling back to '%s'",
                self._config.model.model_name,
                attempts,
                last_error,
                self._config.fallback.model_name,
            )
            fb_attempts = 1 + self._config.fallback.max_retries
            for _ in range(fb_attempts):
                parsed_fb, fb_err = await self._call_and_validate(
                    client=self._fallback,
                    request=request,
                    prompt=prompt,
                    default_model=self._config.fallback.model_name,
                    valid_ids=valid_ids,
                    timeout_s=self._config.fallback.timeout_s,
                )
                if parsed_fb is not None:
                    return parsed_fb
                last_error = fb_err

        self._metrics.inc("scorer_errors_total")
        raise ScorerInferenceError(
            f"M10 scoring failed for '{request.dimension.value}': {last_error}"
        )

    @staticmethod
    def _build_prompt(request: ScoreRequest, evidence_block: str) -> str:
        dim = request.dimension.value
        rv = request.resolved_rubric_version
        return (
            f"Score the idea on {dim} using rubric {rv}. Reply with JSON only.\n"
            f"IDEA: {request.idea.name} — {request.idea.summary} "
            f"Problem: {request.idea.problem} Customer: {request.idea.customer}.\n"
            f"FEATURES: {json.dumps(request.features, sort_keys=True)}\n"
            f"{evidence_block}"
        )

    async def _call_and_validate(
        self,
        *,
        client: LocalModelClient | HostedFallbackClient,
        request: ScoreRequest,
        prompt: str,
        default_model: str,
        valid_ids: set[str],
        timeout_s: float,
    ) -> tuple[DimensionScore | None, str | None]:
        try:
            raw = await client.score(request, prompt=prompt, timeout_s=timeout_s)
        except (ClientTimeoutError, TimeoutError, ClientTransportError, Exception) as exc:
            return None, f"{type(exc).__name__}: {exc}"

        try:
            payload = json.loads(raw) if isinstance(raw, str) else dict(raw)
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            return None, f"Invalid JSON: {exc}"

        if not isinstance(payload, dict):
            return None, "Model output must be a JSON object"

        ev_ids = payload.get("evidence_ids")
        if self._config.guardrails.require_valid_evidence_ids and isinstance(ev_ids, list):
            ev_ids = list(dict.fromkeys(eid for eid in ev_ids if eid in valid_ids))

        normalized: dict[str, Any] = {
            "dimension": payload.get("dimension", request.dimension.value),
            "score": payload.get("score"),
            "confidence": payload.get("confidence"),
            "evidence_ids": ev_ids,
            "features": payload.get("features", request.features),
            "reason": payload.get("reason"),
            "rubric_version": payload.get("rubric_version", request.resolved_rubric_version),
            "model": payload.get("model", default_model),
        }
        try:
            score = DimensionScore.model_validate(normalized)
        except ValidationError as exc:
            return None, f"Schema validation error: {exc}"

        if score.dimension != request.dimension:
            return None, (
                f"Dimension mismatch: expected '{request.dimension.value}', "
                f"got '{score.dimension.value}'"
            )
        return score, None
