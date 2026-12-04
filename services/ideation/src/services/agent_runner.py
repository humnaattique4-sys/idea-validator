"""Schema-validated model runner with capped 1-retry and FallbackModelClient."""

from __future__ import annotations

import json
import logging
import time
from datetime import UTC, datetime
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from prompts.loader import PromptSpec
from services.ideation.src.clients import (
    FallbackModelClient,
    IdeationClientTimeoutError,
    IdeationClientTransportError,
    IdeationModelClient,
    M13Client,
)
from services.ideation.src.repositories import IdeationConfig, MetricsRepository
from shared.schemas import TraceRecord

logger = logging.getLogger(__name__)
TModel = TypeVar("TModel", bound=BaseModel)


class StepCounter:
    """Monotonic step_id allocator across an ideation run."""

    def __init__(self, start: int = 1) -> None:
        self._value = start
        self.trace_ids: list[int] = []

    def next_id(self) -> int:
        val = self._value
        self._value += 1
        self.trace_ids.append(val)
        return val


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4) if text else 0


class AgentRunner:
    """Executes Ideator, Gap Analyst, and Skeptic behind primary + fallback model clients."""

    def __init__(
        self,
        *,
        config: IdeationConfig,
        metrics: MetricsRepository,
        primary_model: IdeationModelClient,
        fallback_model: FallbackModelClient | None,
        m13: M13Client,
    ) -> None:
        self._config = config
        self._metrics = metrics
        self._primary = primary_model
        self._fallback = fallback_model
        self._m13 = m13

    async def run_agent(
        self,
        *,
        run_id: str,
        prompt: PromptSpec,
        payload: dict[str, Any],
        output_schema: type[TModel],
        steps: StepCounter,
        parent_step: int | None = None,
    ) -> tuple[TModel | None, bool, int, int | None]:
        """Call primary model (retry once), then fallback model; record prompt_version."""
        primary_cfg = self._config.clients.primary_model
        primary_attempts = 1 + primary_cfg.max_retries
        tokens_used = 0
        last_step: int | None = None
        payload_tokens = _estimate_tokens(json.dumps(payload))

        for attempt in range(primary_attempts):
            step_id = steps.next_id()
            last_step = step_id
            parsed, err, latency_ms, raw_repr = await self._call_model(
                client=self._primary,
                prompt=prompt,
                payload=payload,
                output_schema=output_schema,
                timeout_s=primary_cfg.timeout_s,
            )
            out_tokens = _estimate_tokens(raw_repr)
            tokens_used += payload_tokens + out_tokens
            await self._emit_trace(
                TraceRecord(
                    run_id=run_id,
                    step_id=step_id,
                    parent_step=parent_step,
                    agent=prompt.agent,
                    kind="llm_call",
                    input={"round_num": payload.get("round_num"), "prompt": prompt.version_string},
                    output=parsed.model_dump(mode="json") if parsed else raw_repr,
                    tokens_in=payload_tokens,
                    tokens_out=out_tokens,
                    latency_ms=latency_ms,
                    retries=attempt,
                    model=primary_cfg.model_name,
                    prompt_version=prompt.version_string,
                    fallback=False,
                    error=err,
                    ts=utc_now_iso(),
                )
            )
            if parsed is not None:
                return parsed, False, tokens_used, step_id

        if self._fallback is None:
            return None, True, tokens_used, last_step

        self._metrics.inc("ideation_model_fallbacks_total")
        fb_cfg = self._config.clients.fallback_model
        fb_attempts = 1 + fb_cfg.max_retries
        for attempt in range(fb_attempts):
            step_id = steps.next_id()
            last_step = step_id
            parsed, err, latency_ms, raw_repr = await self._call_model(
                client=self._fallback,
                prompt=prompt,
                payload=payload,
                output_schema=output_schema,
                timeout_s=fb_cfg.timeout_s,
            )
            out_tokens = _estimate_tokens(raw_repr)
            tokens_used += payload_tokens + out_tokens
            await self._emit_trace(
                TraceRecord(
                    run_id=run_id,
                    step_id=step_id,
                    parent_step=parent_step,
                    agent=prompt.agent,
                    kind="llm_call",
                    input={"round_num": payload.get("round_num"), "prompt": prompt.version_string},
                    output=parsed.model_dump(mode="json") if parsed else raw_repr,
                    tokens_in=payload_tokens,
                    tokens_out=out_tokens,
                    latency_ms=latency_ms,
                    retries=attempt,
                    model=fb_cfg.model_name,
                    prompt_version=prompt.version_string,
                    fallback=True,
                    error=err,
                    ts=utc_now_iso(),
                )
            )
            if parsed is not None:
                return parsed, True, tokens_used, step_id

        return None, True, tokens_used, last_step

    @staticmethod
    async def _call_model(
        *,
        client: IdeationModelClient | FallbackModelClient,
        prompt: PromptSpec,
        payload: dict[str, Any],
        output_schema: type[TModel],
        timeout_s: float,
    ) -> tuple[TModel | None, str | None, float, str]:
        t0 = time.perf_counter()
        try:
            raw = await client.generate(prompt, payload, timeout_s=timeout_s)
        except (
            IdeationClientTimeoutError,
            IdeationClientTransportError,
            TimeoutError,
            Exception,
        ) as exc:
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            return None, f"{type(exc).__name__}: {exc}", latency_ms, ""

        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        raw_repr = raw if isinstance(raw, str) else json.dumps(raw)
        try:
            decoded = json.loads(raw) if isinstance(raw, str) else dict(raw)
            if not isinstance(decoded, dict):
                raise ValueError("Agent reply must decode to a JSON object")
            validated = output_schema.model_validate(decoded)
            return validated, None, latency_ms, raw_repr
        except (json.JSONDecodeError, ValidationError, TypeError, ValueError) as exc:
            return None, f"Invalid agent output ({type(exc).__name__}): {exc}", latency_ms, raw_repr

    async def _emit_trace(self, record: TraceRecord) -> None:
        try:
            await self._m13.trace(record, timeout_s=self._config.clients.m13.timeout_s)
        except Exception as exc:  # pragma: no cover
            logger.warning("Failed to emit M13 trace step %s: %s", record.step_id, exc)
