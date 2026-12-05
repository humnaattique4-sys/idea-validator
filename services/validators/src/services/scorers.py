"""Four parallel M9 Validation scorers with validation, retry, fallback, and tracing."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError

from rubrics.loader import RubricSpec
from services.validators.src.clients import (
    ClientTimeoutError,
    ClientTransportError,
    HostedModelClient,
    M6Client,
    M10Client,
    M13Client,
)
from services.validators.src.repositories import ValidatorsConfig
from services.validators.src.services.features import (
    compute_competition_features,
    compute_demand_pain_features,
    compute_differentiation_features,
    compute_feasibility_features,
    compute_learning_features,
    compute_risk_features,
)
from services.validators.src.services.sanitizer import sanitize_evidence
from shared.schemas import (
    AbstainResult,
    DimensionName,
    DimensionScore,
    EvidenceItem,
    IdeaCard,
    StudentProfile,
    TraceRecord,
)

logger = logging.getLogger(__name__)


class StepIdCounter:
    """Monotonic step_id allocator for concurrent asyncio tasks within a single run."""

    def __init__(self, start: int = 1) -> None:
        self._value = start

    def next_id(self) -> int:
        current = self._value
        self._value += 1
        return current


@dataclass(frozen=True)
class ScorerContext:
    """Optional upstream context (such as M7 trend-growth) passed into scorers."""

    trend_growth: float | None = None
    trend_matched: bool | None = None
    trend_niche: str | None = None
    trend_status: str | None = None


@dataclass(frozen=True)
class ScorerOutcome:
    """Output produced by one scorer (1 or 2 dimensions)."""

    scores: list[DimensionScore]
    abstains: list[AbstainResult]
    injection_flags: list[str]


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4) if text else 0


class BaseScorer:
    """Shared M6 retrieval, sanitization, retry/fallback scoring, grounding, and M13 tracing."""

    agent_name: str
    dimensions: tuple[DimensionName, ...]

    def __init__(
        self,
        *,
        m6: M6Client,
        m10: M10Client,
        hosted: HostedModelClient,
        m13: M13Client,
        rubrics: dict[DimensionName, RubricSpec],
        config: ValidatorsConfig,
        step_counter: StepIdCounter,
    ) -> None:
        self._m6 = m6
        self._m10 = m10
        self._hosted = hosted
        self._m13 = m13
        self._rubrics = rubrics
        self._config = config
        self._steps = step_counter

    async def run(
        self,
        idea: IdeaCard,
        profile: StudentProfile,
        run_id: str,
        *,
        context: ScorerContext | None = None,
    ) -> ScorerOutcome:
        """Execute search -> sanitize -> compute features -> score + ground -> trace."""
        raise NotImplementedError

    async def _retrieve_and_sanitize(
        self,
        *,
        run_id: str,
        query: str,
        filters: dict[str, Any],
    ) -> tuple[list[EvidenceItem], list[str], str, int | None, str | None]:
        """Search M6 with configured retries/timeout, sanitize quotes, and emit tool trace."""
        max_attempts = 1 + self._config.clients.m6.max_retries
        timeout_s = self._config.clients.m6.timeout_s
        last_error: str | None = None
        items: list[EvidenceItem] = []

        for attempt in range(max_attempts):
            step_id = self._steps.next_id()
            t0 = time.perf_counter()
            try:
                items = await self._m6.search(query, filters, timeout_s=timeout_s)
                latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                sanitized = sanitize_evidence(
                    items,
                    strip_instruction_like_text=self._config.guardrails.strip_instruction_like_text,
                    delimit_untrusted_data=self._config.guardrails.delimit_untrusted_data,
                )
                await self._emit_trace(
                    TraceRecord(
                        run_id=run_id,
                        step_id=step_id,
                        parent_step=None,
                        agent=self.agent_name,
                        kind="tool_call",
                        tool="search_kb",
                        input={"query": query, "filters": filters},
                        output={
                            "count": len(sanitized.items),
                            "evidence_ids": [e.evidence_id for e in sanitized.items],
                            "injection_flags": sanitized.flags,
                        },
                        latency_ms=latency_ms,
                        retries=attempt,
                        error=None,
                        ts=_utc_now_iso(),
                    )
                )
                return sanitized.items, sanitized.flags, sanitized.prompt_block, step_id, None
            except (ClientTimeoutError, TimeoutError, ClientTransportError, Exception) as exc:
                latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                last_error = f"{type(exc).__name__}: {exc}"
                await self._emit_trace(
                    TraceRecord(
                        run_id=run_id,
                        step_id=step_id,
                        parent_step=None,
                        agent=self.agent_name,
                        kind="tool_call",
                        tool="search_kb",
                        input={"query": query, "filters": filters},
                        output=None,
                        latency_ms=latency_ms,
                        retries=attempt,
                        error=last_error,
                        ts=_utc_now_iso(),
                    )
                )

        return [], [], "", None, last_error or "M6 search failed"

    async def _score_dimension(
        self,
        *,
        run_id: str,
        parent_step: int | None,
        dimension: DimensionName,
        idea: IdeaCard,
        profile: StudentProfile,
        evidence: list[EvidenceItem],
        prompt_block: str,
        features: dict[str, Any],
        retrieval_error: str | None,
    ) -> DimensionScore | AbstainResult:
        rubric = self._rubrics[dimension]

        if retrieval_error is not None:
            abstain = AbstainResult(
                dimension=dimension,
                reason=f"Evidence retrieval failed: {retrieval_error}",
                missing=["retrieved_evidence"],
            )
            await self._emit_decision(run_id, parent_step, abstain, fallback=False)
            return abstain

        if not evidence:
            abstain = AbstainResult(
                dimension=dimension,
                reason=f"No evidence retrieved from M6 for {dimension.value}",
                missing=["retrieved_evidence"],
            )
            await self._emit_decision(run_id, parent_step, abstain, fallback=False)
            return abstain

        valid_ids = {item.evidence_id for item in evidence}
        validated_score, used_fallback, last_step, model_err = await self._invoke_with_fallback(
            run_id=run_id,
            parent_step=parent_step,
            rubric=rubric,
            idea=idea,
            profile=profile,
            evidence=evidence,
            prompt_block=prompt_block,
            features=features,
        )

        if validated_score is None:
            abstain = AbstainResult(
                dimension=dimension,
                reason=f"Scoring failed validation/fallback: {model_err or 'unknown error'}",
                missing=["valid_model_score"],
            )
            await self._emit_decision(
                run_id, last_step or parent_step, abstain, fallback=used_fallback
            )
            return abstain

        if self._config.guardrails.require_valid_evidence_ids:
            grounded_ids = list(
                dict.fromkeys(eid for eid in validated_score.evidence_ids if eid in valid_ids)
            )
            dropped_ids = [eid for eid in validated_score.evidence_ids if eid not in valid_ids]
        else:
            grounded_ids = list(dict.fromkeys(validated_score.evidence_ids))
            dropped_ids = []

        if not grounded_ids:
            abstain = AbstainResult(
                dimension=dimension,
                reason=(
                    f"No cited evidence_ids matched retrieved M6 evidence for {dimension.value} "
                    f"(dropped invented IDs: {dropped_ids})"
                ),
                missing=["valid_evidence_ids"],
            )
            await self._emit_decision(
                run_id,
                last_step or parent_step,
                abstain,
                fallback=used_fallback,
                extra={"dropped_invented_ids": dropped_ids},
            )
            return abstain

        final_score = validated_score.model_copy(
            update={
                "dimension": dimension,
                "evidence_ids": grounded_ids,
                "features": features,
                "rubric_version": rubric.version_string,
            }
        )
        await self._emit_decision(
            run_id,
            last_step or parent_step,
            final_score,
            fallback=used_fallback,
            extra={"dropped_invented_ids": dropped_ids},
        )
        return final_score

    async def _invoke_with_fallback(
        self,
        *,
        run_id: str,
        parent_step: int | None,
        rubric: RubricSpec,
        idea: IdeaCard,
        profile: StudentProfile,
        evidence: list[EvidenceItem],
        prompt_block: str,
        features: dict[str, Any],
    ) -> tuple[DimensionScore | None, bool, int | None, str | None]:
        """Try M10 up to 1 + m10.max_retries times, then Hosted fallback."""
        m10_attempts = 1 + self._config.clients.m10.max_retries
        last_err: str | None = None
        last_step: int | None = None

        for attempt in range(m10_attempts):
            step_id = self._steps.next_id()
            last_step = step_id
            parsed, err, latency_ms, raw_repr = await self._call_single_model(
                client=self._m10,
                default_model="scorer-lora",
                rubric=rubric,
                idea=idea,
                profile=profile,
                evidence=evidence,
                prompt_block=prompt_block,
                features=features,
                timeout_s=self._config.clients.m10.timeout_s,
            )
            await self._emit_trace(
                TraceRecord(
                    run_id=run_id,
                    step_id=step_id,
                    parent_step=parent_step,
                    agent=self.agent_name,
                    kind="llm_call",
                    tool=None,
                    input={"dimension": rubric.dimension.value, "features": features},
                    output=parsed.model_dump(mode="json") if parsed else raw_repr,
                    tokens_in=_estimate_tokens(prompt_block),
                    tokens_out=_estimate_tokens(raw_repr),
                    latency_ms=latency_ms,
                    retries=attempt,
                    model=parsed.model if parsed else "scorer-lora",
                    fallback=False,
                    error=err,
                    ts=_utc_now_iso(),
                )
            )
            if parsed is not None:
                return parsed, False, step_id, None
            last_err = err

        # Fallback to HostedModelClient (also strictly capped by hosted_model.max_retries).
        hosted_attempts = 1 + self._config.clients.hosted_model.max_retries
        fallback_model_name = (
            self._config.clients.hosted_model.model_name or "hosted-fallback@v1"
        )
        for attempt in range(hosted_attempts):
            step_id = self._steps.next_id()
            last_step = step_id
            parsed, err, latency_ms, raw_repr = await self._call_single_model(
                client=self._hosted,
                default_model=fallback_model_name,
                rubric=rubric,
                idea=idea,
                profile=profile,
                evidence=evidence,
                prompt_block=prompt_block,
                features=features,
                timeout_s=self._config.clients.hosted_model.timeout_s,
            )
            await self._emit_trace(
                TraceRecord(
                    run_id=run_id,
                    step_id=step_id,
                    parent_step=parent_step,
                    agent=self.agent_name,
                    kind="llm_call",
                    tool=None,
                    input={"dimension": rubric.dimension.value, "features": features},
                    output=parsed.model_dump(mode="json") if parsed else raw_repr,
                    tokens_in=_estimate_tokens(prompt_block),
                    tokens_out=_estimate_tokens(raw_repr),
                    latency_ms=latency_ms,
                    retries=attempt,
                    model=parsed.model if parsed else fallback_model_name,
                    fallback=True,
                    error=err,
                    ts=_utc_now_iso(),
                )
            )
            if parsed is not None:
                return parsed, True, step_id, None
            last_err = err

        return None, True, last_step, last_err

    @staticmethod
    async def _call_single_model(
        *,
        client: M10Client | HostedModelClient,
        default_model: str,
        rubric: RubricSpec,
        idea: IdeaCard,
        profile: StudentProfile,
        evidence: list[EvidenceItem],
        prompt_block: str,
        features: dict[str, Any],
        timeout_s: float,
    ) -> tuple[DimensionScore | None, str | None, float, str]:
        t0 = time.perf_counter()
        try:
            raw = await client.score(
                rubric,
                idea,
                evidence,
                features=features,
                profile=profile,
                prompt_context=prompt_block,
                timeout_s=timeout_s,
            )
        except (ClientTimeoutError, TimeoutError, ClientTransportError, Exception) as exc:
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            return None, f"{type(exc).__name__}: {exc}", latency_ms, ""

        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        raw_repr = raw if isinstance(raw, str) else json.dumps(raw)
        try:
            payload = json.loads(raw) if isinstance(raw, str) else dict(raw)
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            return None, f"Invalid JSON from model: {exc}", latency_ms, raw_repr

        if not isinstance(payload, dict):
            return None, "Model reply must decode to a JSON object", latency_ms, raw_repr

        normalized: dict[str, Any] = {
            "dimension": payload.get("dimension", rubric.dimension.value),
            "score": payload.get("score"),
            "confidence": payload.get("confidence"),
            "evidence_ids": payload.get("evidence_ids"),
            "features": payload.get("features", features),
            "reason": payload.get("reason"),
            "rubric_version": payload.get("rubric_version", rubric.version_string),
            "model": payload.get("model", default_model),
        }
        try:
            validated = DimensionScore.model_validate(normalized)
        except ValidationError as exc:
            return None, f"DimensionScore schema validation failed: {exc}", latency_ms, raw_repr

        if validated.dimension != rubric.dimension:
            return (
                None,
                f"Dimension mismatch: expected '{rubric.dimension.value}', "
                f"got '{validated.dimension.value}'",
                latency_ms,
                raw_repr,
            )
        return validated, None, latency_ms, raw_repr

    async def _emit_decision(
        self,
        run_id: str,
        parent_step: int | None,
        result: DimensionScore | AbstainResult,
        *,
        fallback: bool,
        extra: dict[str, Any] | None = None,
    ) -> None:
        output = result.model_dump(mode="json")
        if extra:
            output["meta"] = extra
        if isinstance(result, AbstainResult):
            output["abstained"] = True
        await self._emit_trace(
            TraceRecord(
                run_id=run_id,
                step_id=self._steps.next_id(),
                parent_step=parent_step,
                agent=self.agent_name,
                kind="decision",
                tool=None,
                input={"dimension": result.dimension.value},
                output=output,
                fallback=fallback,
                error=result.reason if isinstance(result, AbstainResult) else None,
                ts=_utc_now_iso(),
            )
        )

    async def _emit_trace(self, record: TraceRecord) -> None:
        try:
            await self._m13.trace(record, timeout_s=self._config.clients.m13.timeout_s)
        except Exception as exc:  # pragma: no cover - defensive best-effort telemetry
            logger.warning("Failed to emit M13 trace step %s: %s", record.step_id, exc)


class DemandPainScorer(BaseScorer):
    """Scorer 1: evaluates Demand and Pain."""

    agent_name = "demand_pain_scorer"
    dimensions = (DimensionName.DEMAND_PAIN,)

    async def run(
        self,
        idea: IdeaCard,
        profile: StudentProfile,
        run_id: str,
        *,
        context: ScorerContext | None = None,
    ) -> ScorerOutcome:
        query = f"demand pain complaints {idea.name} {idea.problem}"
        filters = {"niche_tags": idea.niche_tags, "top_k": self._config.clients.m6.top_k}
        evidence, flags, prompt_block, search_step, err = await self._retrieve_and_sanitize(
            run_id=run_id, query=query, filters=filters
        )
        trend_context_provided = context is not None and (
            context.trend_growth is not None
            or context.trend_matched is not None
            or context.trend_niche is not None
            or context.trend_status is not None
        )
        features = (
            compute_demand_pain_features(
                evidence,
                trend_growth_override=context.trend_growth if context else None,
                trend_context_provided=trend_context_provided,
            )
            if evidence
            else {}
        )
        if evidence:
            trend_val = features.get("trend_growth")
            trend_str = "unknown" if trend_val is None else str(trend_val)
            ctx_parts = [f"trend_growth={trend_str}"]
            if context and context.trend_niche:
                ctx_parts.append(f"niche={context.trend_niche}")
            if context and context.trend_status:
                ctx_parts.append(f"status={context.trend_status}")
            prompt_block = f"TREND_CONTEXT: {', '.join(ctx_parts)}\n{prompt_block}"
        result = await self._score_dimension(
            run_id=run_id,
            parent_step=search_step,
            dimension=DimensionName.DEMAND_PAIN,
            idea=idea,
            profile=profile,
            evidence=evidence,
            prompt_block=prompt_block,
            features=features,
            retrieval_error=err,
        )
        return _pack_outcome([result], flags)


class CompetitionDiffScorer(BaseScorer):
    """Scorer 2: evaluates Competition and Differentiation (outputs 2 DimensionScores)."""

    agent_name = "competition_differentiation_scorer"
    dimensions = (DimensionName.COMPETITION, DimensionName.DIFFERENTIATION)

    async def run(
        self,
        idea: IdeaCard,
        profile: StudentProfile,
        run_id: str,
        *,
        context: ScorerContext | None = None,
    ) -> ScorerOutcome:
        del context
        query = f"competitors alternatives gaps {idea.name} {idea.summary}"
        filters = {"niche_tags": idea.niche_tags, "top_k": self._config.clients.m6.top_k}
        evidence, flags, prompt_block, search_step, err = await self._retrieve_and_sanitize(
            run_id=run_id, query=query, filters=filters
        )
        comp_features = compute_competition_features(evidence) if evidence else {}
        diff_features = compute_differentiation_features(idea, evidence) if evidence else {}

        comp_res = await self._score_dimension(
            run_id=run_id,
            parent_step=search_step,
            dimension=DimensionName.COMPETITION,
            idea=idea,
            profile=profile,
            evidence=evidence,
            prompt_block=prompt_block,
            features=comp_features,
            retrieval_error=err,
        )
        diff_res = await self._score_dimension(
            run_id=run_id,
            parent_step=search_step,
            dimension=DimensionName.DIFFERENTIATION,
            idea=idea,
            profile=profile,
            evidence=evidence,
            prompt_block=prompt_block,
            features=diff_features,
            retrieval_error=err,
        )
        return _pack_outcome([comp_res, diff_res], flags)


class FeasibilityScorer(BaseScorer):
    """Scorer 3: evaluates student-specific Feasibility and Learning/Portfolio value."""

    agent_name = "feasibility_learning_scorer"
    dimensions = (DimensionName.FEASIBILITY, DimensionName.LEARNING)

    async def run(
        self,
        idea: IdeaCard,
        profile: StudentProfile,
        run_id: str,
        *,
        context: ScorerContext | None = None,
    ) -> ScorerOutcome:
        del context
        query = f"implementation effort architecture {idea.name} {' '.join(profile.skills)}"
        filters = {"niche_tags": idea.niche_tags, "top_k": self._config.clients.m6.top_k}
        evidence, flags, prompt_block, search_step, err = await self._retrieve_and_sanitize(
            run_id=run_id, query=query, filters=filters
        )
        feas_features = (
            compute_feasibility_features(
                idea,
                profile,
                evidence,
                hours_per_week_is_per_person=self._config.execution.hours_per_week_is_per_person,
                default_estimated_hours=self._config.execution.default_estimated_hours,
            )
            if evidence
            else {}
        )
        learn_features = (
            compute_learning_features(
                idea, profile, evidence, feasibility_features=feas_features
            )
            if evidence
            else {}
        )

        feas_res = await self._score_dimension(
            run_id=run_id,
            parent_step=search_step,
            dimension=DimensionName.FEASIBILITY,
            idea=idea,
            profile=profile,
            evidence=evidence,
            prompt_block=prompt_block,
            features=feas_features,
            retrieval_error=err,
        )
        learn_res = await self._score_dimension(
            run_id=run_id,
            parent_step=search_step,
            dimension=DimensionName.LEARNING,
            idea=idea,
            profile=profile,
            evidence=evidence,
            prompt_block=prompt_block,
            features=learn_features,
            retrieval_error=err,
        )
        return _pack_outcome([feas_res, learn_res], flags)


class RiskScorer(BaseScorer):
    """Scorer 4: evaluates legal, privacy, safety, and platform-dependency Risk."""

    agent_name = "risk_scorer"
    dimensions = (DimensionName.RISK,)

    async def run(
        self,
        idea: IdeaCard,
        profile: StudentProfile,
        run_id: str,
        *,
        context: ScorerContext | None = None,
    ) -> ScorerOutcome:
        del context
        query = f"legal privacy safety platform risk {idea.name} {idea.problem}"
        filters = {"niche_tags": idea.niche_tags, "top_k": self._config.clients.m6.top_k}
        evidence, flags, prompt_block, search_step, err = await self._retrieve_and_sanitize(
            run_id=run_id, query=query, filters=filters
        )
        features = compute_risk_features(idea, evidence) if evidence else {}
        result = await self._score_dimension(
            run_id=run_id,
            parent_step=search_step,
            dimension=DimensionName.RISK,
            idea=idea,
            profile=profile,
            evidence=evidence,
            prompt_block=prompt_block,
            features=features,
            retrieval_error=err,
        )
        return _pack_outcome([result], flags)


def _pack_outcome(
    results: list[DimensionScore | AbstainResult], flags: list[str]
) -> ScorerOutcome:
    scores = [item for item in results if isinstance(item, DimensionScore)]
    abstains = [item for item in results if isinstance(item, AbstainResult)]
    return ScorerOutcome(scores=scores, abstains=abstains, injection_flags=flags)


ScorerFactory = Callable[..., BaseScorer]
