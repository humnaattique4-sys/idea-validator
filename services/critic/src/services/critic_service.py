"""M12 Claim verification, M11 challenge review, U8 re-check, and judge fallback."""

from __future__ import annotations

import json
import logging
import re
import time
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from services.critic.src.clients import (
    CriticClientTimeoutError,
    CriticClientTransportError,
    CriticJudgeClient,
    M13Client,
)
from services.critic.src.repositories import CriticConfig, MetricsRepository
from shared.guardrails.sanitizer import sanitize_evidence
from shared.schemas import (
    ChallengeCheckRequest,
    ChallengeCheckResponse,
    ChallengeObjection,
    ClaimCheckRequest,
    ClaimCheckResponse,
    ClaimCheckResult,
    ClaimInput,
    EvidenceItem,
    TraceRecord,
    U8ChallengeRequest,
    U8ChallengeResponse,
)

logger = logging.getLogger(__name__)

_STOPWORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "that",
        "this",
        "from",
        "are",
        "was",
        "were",
        "have",
        "has",
        "had",
        "not",
        "but",
        "all",
        "any",
        "can",
        "will",
        "into",
        "about",
        "more",
        "than",
        "very",
        "some",
        "only",
    }
)


class _JudgeReply(BaseModel):
    """Strict schema expected from optional CriticJudgeClient."""

    model_config = ConfigDict(extra="ignore")

    supported: bool
    reason: str = Field(min_length=1)
    model: str | None = None


class StepCounter:
    """Monotonic step_id allocator per service call."""

    def __init__(self, start: int = 1) -> None:
        self._value = start

    def next_id(self) -> int:
        val = self._value
        self._value += 1
        return val


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _content_tokens(text: str) -> set[str]:
    words = [w for w in re.findall(r"[a-z0-9]{2,}", text.lower()) if w not in _STOPWORDS]
    if words:
        return set(words)
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def _compute_quote_overlap(claim_text: str, cited_items: list[EvidenceItem]) -> float:
    claim_tokens = _content_tokens(claim_text)
    if not claim_tokens or not cited_items:
        return 0.0
    quote_tokens = _content_tokens(" ".join(item.quote for item in cited_items))
    return round(len(claim_tokens & quote_tokens) / len(claim_tokens), 3)


class CriticService:
    """Deterministic claim/challenge verifier with optional downgrading judge and tracing."""

    def __init__(
        self,
        *,
        config: CriticConfig,
        metrics: MetricsRepository,
        m13: M13Client,
        judge: CriticJudgeClient | None = None,
    ) -> None:
        self._config = config
        self._metrics = metrics
        self._m13 = m13
        self._judge = judge

    async def check_claims(self, request: ClaimCheckRequest) -> ClaimCheckResponse:
        """Verify claims against provided evidence items and emit TraceRecords."""
        steps = StepCounter(start=1)
        sanitized = sanitize_evidence(
            request.evidence,
            strip_instruction_like_text=self._config.guardrails.strip_instruction_like_text,
            delimit_untrusted_data=self._config.guardrails.delimit_untrusted_data,
        )
        if sanitized.flags:
            self._metrics.inc("critic_blocked_injections_total", len(sanitized.flags))
            await self._emit_trace(
                TraceRecord(
                    run_id=request.run_id,
                    step_id=steps.next_id(),
                    parent_step=None,
                    agent="critic_sanitizer",
                    kind="decision",
                    input={"evidence_count": len(request.evidence)},
                    output={"injection_flags": sanitized.flags},
                    error=f"Neutralized {len(sanitized.flags)} evidence injection(s)",
                    ts=_utc_now_iso(),
                )
            )

        evidence_by_id = {item.evidence_id: item for item in sanitized.items}
        results: list[ClaimCheckResult] = []
        for claim_item in request.claims:
            res = await self._evaluate_single_claim(
                run_id=request.run_id,
                claim_item=claim_item,
                evidence_by_id=evidence_by_id,
                use_judge=request.use_judge,
                steps=steps,
            )
            results.append(res)

        return ClaimCheckResponse(
            run_id=request.run_id,
            results=results,
            injection_flags=sanitized.flags,
        )

    async def review_challenges(self, request: ChallengeCheckRequest) -> ChallengeCheckResponse:
        """Check Skeptic objections and emit M11-compatible ChallengeObjections."""
        claims = [
            ClaimInput(
                claim_id=f"obj_{idx}",
                claim=obj.claim,
                evidence_ids=obj.evidence_ids,
            )
            for idx, obj in enumerate(request.objections)
        ]
        if not claims:
            return ChallengeCheckResponse(
                run_id=request.run_id, objections=[], results=[], injection_flags=[]
            )

        checked = await self.check_claims(
            ClaimCheckRequest(
                run_id=request.run_id,
                claims=claims,
                evidence=request.evidence,
                use_judge=request.use_judge,
            )
        )
        m11_objections = [
            ChallengeObjection(
                dimension=obj.dimension,
                claim=obj.claim,
                evidence_ids=(
                    res.valid_evidence_ids if res.supported else list(obj.evidence_ids)
                ),
                accepted=res.supported,
            )
            for obj, res in zip(request.objections, checked.results, strict=True)
        ]
        return ChallengeCheckResponse(
            run_id=request.run_id,
            objections=m11_objections,
            results=checked.results,
            injection_flags=checked.injection_flags,
        )

    async def challenge_single_claim(self, request: U8ChallengeRequest) -> U8ChallengeResponse:
        """Handle U8 'Challenge' button: re-check a single claim and return defend/remove."""
        checked = await self.check_claims(
            ClaimCheckRequest(
                run_id=request.run_id,
                claims=[request.claim],
                evidence=request.evidence,
                use_judge=request.use_judge,
            )
        )
        res = checked.results[0]
        return U8ChallengeResponse(
            run_id=request.run_id,
            decision="defend" if res.supported else "remove",
            supported=res.supported,
            reason=res.reason,
            valid_evidence_ids=res.valid_evidence_ids,
            invented_evidence_ids=res.invented_evidence_ids,
            injection_flags=checked.injection_flags,
        )

    async def _evaluate_single_claim(
        self,
        *,
        run_id: str,
        claim_item: ClaimInput,
        evidence_by_id: dict[str, EvidenceItem],
        use_judge: bool,
        steps: StepCounter,
    ) -> ClaimCheckResult:
        self._metrics.inc("critic_checks_total")
        cited_ids = list(dict.fromkeys(claim_item.evidence_ids))

        if not cited_ids:
            res = ClaimCheckResult(
                claim_id=claim_item.claim_id,
                claim=claim_item.claim,
                supported=False,
                reason="Unsupported: claim has no evidence_ids",
                valid_evidence_ids=[],
                invented_evidence_ids=[],
                quote_overlap=0.0,
            )
            self._metrics.inc("critic_unsupported_claims_total")
            await self._emit_claim_decision(run_id, steps, res)
            return res

        invented_ids = [eid for eid in cited_ids if eid not in evidence_by_id]
        valid_ids = [eid for eid in cited_ids if eid in evidence_by_id]

        # Strict critic rule: ANY invented ID invalidates the claim and names it in the reason.
        if invented_ids:
            res = ClaimCheckResult(
                claim_id=claim_item.claim_id,
                claim=claim_item.claim,
                supported=False,
                reason=(
                    "Unsupported: claim cites invented evidence_id(s) not in provided "
                    f"evidence: {', '.join(invented_ids)}"
                ),
                valid_evidence_ids=valid_ids,
                invented_evidence_ids=invented_ids,
                quote_overlap=0.0,
            )
            self._metrics.inc("critic_unsupported_claims_total")
            await self._emit_claim_decision(run_id, steps, res)
            return res

        cited_items = [evidence_by_id[eid] for eid in valid_ids]
        overlap = _compute_quote_overlap(claim_item.claim, cited_items)
        min_overlap = self._config.claim_check.min_quote_overlap
        det_supported = overlap >= min_overlap

        if not det_supported:
            # Deterministic check failed; judge may NEVER upgrade a failed deterministic check.
            res = ClaimCheckResult(
                claim_id=claim_item.claim_id,
                claim=claim_item.claim,
                supported=False,
                reason=(
                    f"Unsupported: cited quote(s) do not support claim "
                    f"(overlap {overlap:.2f} < {min_overlap:.2f})"
                ),
                valid_evidence_ids=valid_ids,
                invented_evidence_ids=[],
                quote_overlap=overlap,
                downgraded_by_judge=False,
            )
            self._metrics.inc("critic_unsupported_claims_total")
            await self._emit_claim_decision(run_id, steps, res)
            return res

        reason = (
            f"Supported deterministically by {', '.join(valid_ids)} "
            f"(overlap {overlap:.2f} >= {min_overlap:.2f})"
        )
        final_supported = True
        downgraded = False
        fallback_used = False
        parent_step: int | None = None

        if use_judge and self._config.claim_check.enable_optional_judge and self._judge is not None:
            prompt_block = sanitize_evidence(
                cited_items,
                strip_instruction_like_text=False,  # Already sanitized above.
                delimit_untrusted_data=self._config.guardrails.delimit_untrusted_data,
            ).prompt_block
            judge_reply, parent_step, judge_err, retries_used = await self._run_judge(
                run_id=run_id,
                claim=claim_item.claim,
                prompt_block=prompt_block,
                evidence_ids=valid_ids,
                steps=steps,
            )
            if judge_reply is None:
                # Fall back to deterministic result, record error/retries, and increment metric.
                self._metrics.inc("judge_failures_total")
                fallback_used = True
                reason = (
                    f"{reason}; judge failed after {retries_used} retry(s) ({judge_err}), "
                    "fell back to deterministic check"
                )
            else:
                # Judge can only downgrade (AND), never upgrade.
                final_supported = det_supported and judge_reply.supported
                if not final_supported:
                    downgraded = True
                    reason = f"Downgraded by critic judge: {judge_reply.reason}"
                else:
                    reason = f"{reason}; confirmed by judge: {judge_reply.reason}"

        if not final_supported:
            self._metrics.inc("critic_unsupported_claims_total")

        res = ClaimCheckResult(
            claim_id=claim_item.claim_id,
            claim=claim_item.claim,
            supported=final_supported,
            reason=reason,
            valid_evidence_ids=valid_ids,
            invented_evidence_ids=[],
            quote_overlap=overlap,
            downgraded_by_judge=downgraded,
            judge_fallback_used=fallback_used,
        )
        await self._emit_claim_decision(run_id, steps, res, parent_step=parent_step)
        return res

    async def _run_judge(
        self,
        *,
        run_id: str,
        claim: str,
        prompt_block: str,
        evidence_ids: list[str],
        steps: StepCounter,
    ) -> tuple[_JudgeReply | None, int | None, str | None, int]:
        assert self._judge is not None
        max_attempts = 1 + self._config.clients.judge.max_retries
        timeout_s = self._config.clients.judge.timeout_s
        default_model = self._config.clients.judge.model_name
        last_error: str | None = None
        last_step: int | None = None
        retries_used = 0

        for attempt in range(max_attempts):
            retries_used = attempt
            step_id = steps.next_id()
            last_step = step_id
            t0 = time.perf_counter()
            raw_repr = ""
            err: str | None = None
            parsed_reply: _JudgeReply | None = None

            try:
                raw = await self._judge.verify_claim(
                    claim,
                    prompt_block,
                    evidence_ids,
                    timeout_s=timeout_s,
                )
                latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                raw_repr = raw if isinstance(raw, str) else json.dumps(raw)
                decoded = json.loads(raw) if isinstance(raw, str) else dict(raw)
                if not isinstance(decoded, dict):
                    raise ValueError("Judge response must decode to a JSON object")
                parsed_reply = _JudgeReply.model_validate(decoded)
            except (
                CriticClientTimeoutError,
                CriticClientTransportError,
                TimeoutError,
                json.JSONDecodeError,
                ValidationError,
                TypeError,
                ValueError,
            ) as exc:
                latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                err = f"{type(exc).__name__}: {exc}"
                last_error = err

            await self._emit_trace(
                TraceRecord(
                    run_id=run_id,
                    step_id=step_id,
                    parent_step=None,
                    agent="critic_judge",
                    kind="llm_call",
                    input={"claim": claim, "evidence_ids": evidence_ids},
                    output=parsed_reply.model_dump() if parsed_reply else raw_repr,
                    latency_ms=latency_ms,
                    retries=attempt,
                    model=(parsed_reply.model or default_model) if parsed_reply else default_model,
                    fallback=parsed_reply is None and attempt == max_attempts - 1,
                    error=err,
                    ts=_utc_now_iso(),
                )
            )
            if parsed_reply is not None:
                return parsed_reply, step_id, None, attempt

        return None, last_step, last_error, retries_used

    async def _emit_claim_decision(
        self,
        run_id: str,
        steps: StepCounter,
        result: ClaimCheckResult,
        *,
        parent_step: int | None = None,
    ) -> None:
        await self._emit_trace(
            TraceRecord(
                run_id=run_id,
                step_id=steps.next_id(),
                parent_step=parent_step,
                agent="critic_claim_check",
                kind="decision",
                input={"claim": result.claim, "evidence_ids": result.valid_evidence_ids},
                output=result.model_dump(mode="json"),
                fallback=result.judge_fallback_used,
                error=None if result.supported else result.reason,
                ts=_utc_now_iso(),
            )
        )

    async def _emit_trace(self, record: TraceRecord) -> None:
        try:
            await self._m13.trace(record, timeout_s=self._config.clients.m13.timeout_s)
        except Exception as exc:  # pragma: no cover - defensive best-effort telemetry
            logger.warning("Failed to emit M13 trace step %s: %s", record.step_id, exc)
