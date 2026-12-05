"""M3 Orchestrator Validate state machine and U4/U5/U7/U8/U10 workflow controller."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import uuid4

from services.orchestrator.src.clients import (
    ClientTimeoutError,
    ClientTransportError,
    M6Client,
    M7Client,
    M9Client,
    M11Client,
    M12Client,
    M13Client,
)
from services.orchestrator.src.repositories import (
    MetricsRepository,
    MutableRunContext,
    OrchestratorConfig,
    RunRepository,
    utc_now_iso,
)
from services.orchestrator.src.services.gate_inputs import (
    build_input_hashes,
    derive_gate_inputs,
)
from shared.schemas import (
    ALL_DIMENSIONS,
    AnswerRequest,
    ApprovalCheckRequest,
    ApprovalDecisionRequest,
    ApprovalPrompt,
    BudgetConfig,
    ChallengeCheckRequest,
    ChallengeObjection,
    ChallengeRunRequest,
    ClarifyingQuestion,
    DimensionName,
    GateInputs,
    InputRailRequest,
    InsufficientEvidenceResult,
    RejectedChallengeRecord,
    RunHistoryEntry,
    RunSnapshot,
    RunStatus,
    RunVersionRecord,
    ScoreLabel,
    SpendSnapshot,
    TraceRecord,
    TrendGrowthRequest,
    ValidateRequest,
    ValidateScoresRequest,
    ValidateStep,
    VerdictRequest,
    WhatIfRequest,
    WhatIfRunRequest,
)

# Explicit state machine transition table (Project.pdf Figure 3).
VALIDATE_TRANSITIONS: dict[ValidateStep, ValidateStep | None] = {
    ValidateStep.INTAKE: ValidateStep.EVIDENCE,
    ValidateStep.EVIDENCE: ValidateStep.SCORERS,
    ValidateStep.SCORERS: ValidateStep.FEATURES,
    ValidateStep.FEATURES: ValidateStep.VERDICT,
    ValidateStep.VERDICT: ValidateStep.CHALLENGE,
    ValidateStep.CHALLENGE: ValidateStep.STABILITY,
    ValidateStep.STABILITY: ValidateStep.CARD,
    ValidateStep.CARD: None,
}

_COSTLY_STEPS = {
    ValidateStep.INTAKE,
    ValidateStep.EVIDENCE,
    ValidateStep.SCORERS,
    ValidateStep.CHALLENGE,
}


class RunNotFoundError(LookupError):
    """Raised when a run_id does not exist in the repository."""


class InvalidRunStateError(RuntimeError):
    """Raised when an operation is invalid for the current run status."""


class InputRejectedError(ValueError):
    """Raised when M12 input rail rejects user input or clarifying answer."""


class ValidateOrchestrator:
    """Coordinates M6/M7/M9/M11/M12/M13 through an explicit Validate state machine."""

    def __init__(
        self,
        *,
        config: OrchestratorConfig,
        runs: RunRepository,
        metrics: MetricsRepository,
        m6: M6Client,
        m7: M7Client,
        m9: M9Client,
        m11: M11Client,
        m12: M12Client,
        m13: M13Client,
        budget: BudgetConfig | None = None,
    ) -> None:
        self._config = config
        self._budget = budget
        self._runs = runs
        self._metrics = metrics
        self._m6 = m6
        self._m7 = m7
        self._m9 = m9
        self._m11 = m11
        self._m12 = m12
        self._m13 = m13

    async def start_validate(self, request: ValidateRequest) -> RunSnapshot:
        """Create a run identified by run_id and execute until terminal or user pause."""
        run_id = request.run_id or f"run_{uuid4().hex[:12]}"
        if self._runs.get(run_id) is not None:
            raise InvalidRunStateError(f"Run '{run_id}' already exists")

        snapshot = RunSnapshot(
            run_id=run_id,
            idea_id=request.idea.id,
            status=RunStatus.RUNNING,
            current_step=ValidateStep.INTAKE,
            spend=SpendSnapshot(),
        )
        ctx = MutableRunContext(
            snapshot=snapshot,
            request=request,
            active_profile=request.profile,
            estimated_hours=request.estimated_hours,
        )
        self._runs.create(ctx)
        self._metrics.inc("orchestrator_runs_total")
        return await self._drive_from(ctx, ValidateStep.INTAKE)

    async def submit_answer(self, run_id: str, answer: AnswerRequest) -> RunSnapshot:
        """Accept U5 clarifying answers, check M12 input rail, and resume."""
        ctx = self._require_run(run_id)
        if ctx.snapshot.status != RunStatus.AWAITING_ANSWER:
            raise InvalidRunStateError(
                f"Run '{run_id}' is in state '{ctx.snapshot.status.value}', not awaiting_answer"
            )

        # Pass text clarifying answers through M12 /input-rail before storing.
        for key, text_val in answer.answers.items():
            if text_val.strip():
                rail = await self._m12.check_input(
                    InputRailRequest(
                        run_id=run_id,
                        input_type="clarifying_answer",
                        text=text_val,
                    ),
                    timeout_s=self._config.clients.m12.timeout_s,
                )
                await self._trace(
                    ctx,
                    agent="orchestrator_input_rail",
                    kind="decision",
                    tool="m12.input_rail",
                    inp={"field": key, "text": text_val},
                    out=rail.model_dump(mode="json"),
                    err=None if rail.allowed else rail.reason,
                )
                if not rail.allowed:
                    raise InputRejectedError(rail.reason)
                ctx.clarifying_answers[key] = rail.sanitized_text

        if answer.estimated_hours is not None:
            ctx.estimated_hours = answer.estimated_hours
        elif "estimated_hours" in answer.answers:
            try:
                parsed = float(answer.answers["estimated_hours"])
                if parsed > 0:
                    ctx.estimated_hours = parsed
            except ValueError:
                pass

        ctx.snapshot.pending_questions = []
        ctx.snapshot.status = RunStatus.RUNNING
        ctx.snapshot.history.append(
            RunHistoryEntry(
                timestamp=utc_now_iso(),
                step=ValidateStep.INTAKE,
                event="clarifying_answer_received",
                detail=(
                    f"estimated_hours={ctx.estimated_hours}"
                    if ctx.estimated_hours is not None
                    else "estimated_hours still missing"
                ),
            )
        )
        next_step = self._advance_step(ValidateStep.INTAKE)
        assert next_step is not None
        return await self._drive_from(ctx, next_step)

    async def submit_approval(self, run_id: str, decision: ApprovalDecisionRequest) -> RunSnapshot:
        """Accept or decline a paused U4 budget approval request."""
        ctx = self._require_run(run_id)
        if (
            ctx.snapshot.status != RunStatus.AWAITING_APPROVAL
            or ctx.snapshot.pending_approval is None
        ):
            raise InvalidRunStateError(
                f"Run '{run_id}' is not awaiting budget approval"
            )

        pending = ctx.snapshot.pending_approval
        ctx.snapshot.pending_approval = None

        await self._trace(
            ctx,
            agent="orchestrator_budget_gate",
            kind="decision",
            tool="m12.approval_check",
            inp={"step": pending.step.value, "approved": decision.approved},
            out={"approved": decision.approved, "reason": decision.reason},
        )

        if not decision.approved:
            self._metrics.inc("orchestrator_approvals_declined_total")
            ctx.snapshot.status = RunStatus.DECLINED
            ctx.snapshot.history.append(
                RunHistoryEntry(
                    timestamp=utc_now_iso(),
                    step=pending.step,
                    event="budget_declined",
                    detail=decision.reason or f"User declined step '{pending.step.value}'",
                )
            )
            self._emit_event(
                ctx,
                event_type="done",
                step=pending.step,
                message=f"Run declined at step '{pending.step.value}'",
            )
            self._runs.close_subscribers(run_id)
            return ctx.snapshot.model_copy(deep=True)

        # Grant single-step approval strictly for the requested step.
        self._metrics.inc("orchestrator_approvals_granted_total")
        ctx.approved_step_once = pending.step
        ctx.snapshot.status = RunStatus.RUNNING
        ctx.snapshot.history.append(
            RunHistoryEntry(
                timestamp=utc_now_iso(),
                step=pending.step,
                event="budget_approved",
                detail=f"Approved execution of step '{pending.step.value}' only",
            )
        )
        return await self._drive_from(ctx, pending.step)

    async def submit_challenge(self, run_id: str, req: ChallengeRunRequest) -> RunSnapshot:
        """U8: send objections to M12 /challenge, feed only accepted ones to M11."""
        ctx = self._require_run(run_id)
        if ctx.snapshot.verdict is None or ctx.snapshot.gate_inputs is None:
            raise InvalidRunStateError(
                f"Run '{run_id}' does not have a completed verdict to challenge"
            )

        self._metrics.inc("orchestrator_challenges_total")
        resp = await self._m12.review_challenges(
            ChallengeCheckRequest(
                run_id=run_id,
                objections=req.objections,
                evidence=ctx.m6_evidence,
                use_judge=req.use_judge,
            ),
            timeout_s=self._config.clients.m12.timeout_s,
        )

        newly_accepted: list[ChallengeObjection] = []
        now = utc_now_iso()
        for obj, res in zip(resp.objections, resp.results, strict=True):
            if obj.accepted:
                newly_accepted.append(obj)
                ctx.accepted_challenges.append(obj)
            else:
                rejected = RejectedChallengeRecord(
                    dimension=obj.dimension,
                    claim=obj.claim,
                    evidence_ids=obj.evidence_ids,
                    reason=res.reason,
                    ts=now,
                )
                ctx.snapshot.rejected_challenges.append(rejected)
                ctx.snapshot.history.append(
                    RunHistoryEntry(
                        timestamp=now,
                        step=ValidateStep.CHALLENGE,
                        event="challenge_rejected",
                        detail=f"{obj.dimension.value}: {res.reason}",
                    )
                )

        ctx.snapshot.accepted_challenges = list(ctx.accepted_challenges)
        await self._trace(
            ctx,
            agent="orchestrator_challenge",
            kind="decision",
            tool="m12.challenge",
            inp={"submitted": len(req.objections)},
            out={
                "accepted": len(newly_accepted),
                "rejected": len(req.objections) - len(newly_accepted),
            },
        )

        if newly_accepted:
            next_version = ctx.snapshot.version + 1
            six_scores = [ctx.scores_by_dim[d] for d in ALL_DIMENSIONS]
            updated_verdict = await self._m11.compute_verdict(
                VerdictRequest(
                    idea_id=ctx.request.idea.id,
                    version=next_version,
                    run_id=run_id,
                    scores=six_scores,
                    profile=ctx.active_profile,
                    gate_inputs=ctx.snapshot.gate_inputs,
                    challenges=ctx.accepted_challenges,
                ),
                timeout_s=self._config.clients.m11.timeout_s,
            )
            ctx.snapshot.verdict = updated_verdict
            ctx.snapshot.version = updated_verdict.version
            ctx.snapshot.versions.append(
                RunVersionRecord(
                    version=updated_verdict.version,
                    created_at=now,
                    trigger="challenge",
                    verdict=updated_verdict,
                    gate_inputs=ctx.snapshot.gate_inputs,
                    gate_sources=dict(ctx.snapshot.gate_sources),
                    score_labels={d: "measured" for d in ALL_DIMENSIONS},
                    rerun_steps=[ValidateStep.CHALLENGE, ValidateStep.VERDICT],
                    skipped_steps=[
                        ValidateStep.INTAKE,
                        ValidateStep.EVIDENCE,
                        ValidateStep.SCORERS,
                        ValidateStep.FEATURES,
                    ],
                    step_hashes=dict(ctx.step_hashes),
                )
            )
            ctx.snapshot.history.append(
                RunHistoryEntry(
                    timestamp=now,
                    step=ValidateStep.CARD,
                    event="challenge_verdict_updated",
                    detail=(
                        f"Version {updated_verdict.version} computed with "
                        f"{len(newly_accepted)} accepted challenge(s)"
                    ),
                    version=updated_verdict.version,
                )
            )

        self._runs.save(ctx)
        return ctx.snapshot.model_copy(deep=True)

    async def submit_whatif(self, run_id: str, req: WhatIfRunRequest) -> RunSnapshot:
        """U7: re-run only steps whose input hash changed, then call M11 /whatif."""
        ctx = self._require_run(run_id)
        if ctx.snapshot.verdict is None or ctx.snapshot.gate_inputs is None:
            raise InvalidRunStateError(
                f"Run '{run_id}' does not have a completed verdict for what-if"
            )

        self._metrics.inc("orchestrator_whatif_reruns_total")
        new_profile = req.profile or ctx.active_profile
        new_hours = req.estimated_hours if req.estimated_hours is not None else ctx.estimated_hours

        candidate_hashes = build_input_hashes(
            idea=ctx.request.idea,
            m6_query=ctx.request.m6_query,
            profile=new_profile,
            estimated_hours=new_hours,
            evidence=ctx.m6_evidence,
            trend_growth=ctx.snapshot.trend_growth,
            trend_matched=ctx.snapshot.trend_matched,
        )

        rerun_steps: list[ValidateStep] = []
        skipped_steps: list[ValidateStep] = []

        # Evidence and M7 trend hashes remain unchanged during parameter/score what-if.
        skipped_steps.append(ValidateStep.EVIDENCE)

        if candidate_hashes["scorers"] != ctx.step_hashes.get("scorers"):
            rerun_steps.append(ValidateStep.SCORERS)
            resp = await self._m9.validate_scores(
                ValidateScoresRequest(
                    idea=ctx.request.idea,
                    profile=new_profile,
                    run_id=run_id,
                    trend_growth=ctx.snapshot.trend_growth,
                    trend_matched=ctx.snapshot.trend_matched,
                    trend_niche=ctx.snapshot.trend_niche,
                    trend_status=ctx.snapshot.trend_status,
                ),
                timeout_s=self._config.clients.m9.timeout_s,
            )
            if resp.abstains:
                return await self._finalize_insufficient_evidence(
                    ctx,
                    missing_dimensions=[a.dimension for a in resp.abstains],
                    abstain_reasons={a.dimension.value: a.reason for a in resp.abstains},
                    missing_fields=[],
                    gate_sources=ctx.snapshot.gate_sources,
                )
            ctx.scores_by_dim = {s.dimension: s for s in resp.scores}
            ctx.active_profile = new_profile
            candidate_hashes = build_input_hashes(
                idea=ctx.request.idea,
                m6_query=ctx.request.m6_query,
                profile=new_profile,
                estimated_hours=new_hours,
                evidence=ctx.m6_evidence,
                trend_growth=ctx.snapshot.trend_growth,
                trend_matched=ctx.snapshot.trend_matched,
            )
        else:
            skipped_steps.append(ValidateStep.SCORERS)

        if candidate_hashes["features"] != ctx.step_hashes.get("features") or (
            ValidateStep.SCORERS in rerun_steps
        ):
            rerun_steps.append(ValidateStep.FEATURES)
            hours_source = (
                "whatif.estimated_hours"
                if req.estimated_hours is not None
                else ctx.snapshot.gate_sources.get("estimated_hours", "request.estimated_hours")
            )
            raw_gates, gate_sources = derive_gate_inputs(
                idea=ctx.request.idea,
                m6_evidence=ctx.m6_evidence,
                m6_cards=ctx.m6_cards,
                scores_by_dim=ctx.scores_by_dim,
                estimated_hours=new_hours,
                estimated_hours_source=hours_source,
                policy=self._config.workflow,
            )
            gate_inputs = GateInputs.model_validate(raw_gates)
            ctx.estimated_hours = new_hours
        else:
            skipped_steps.append(ValidateStep.FEATURES)
            gate_inputs = ctx.snapshot.gate_inputs
            gate_sources = dict(ctx.snapshot.gate_sources)

        rerun_steps.append(ValidateStep.VERDICT)
        rerun_steps.append(ValidateStep.CARD)

        has_explicit_m11_delta = bool(
            req.score_overrides
            or req.score_deltas
            or req.estimated_hours is not None
            or req.apply_best_change
        )
        m11_req_version = (
            ctx.snapshot.version if has_explicit_m11_delta else ctx.snapshot.version + 1
        )
        six_scores = [ctx.scores_by_dim[d] for d in ALL_DIMENSIONS]
        verdict_v2 = await self._m11.compute_whatif(
            WhatIfRequest(
                idea_id=ctx.request.idea.id,
                version=m11_req_version,
                run_id=run_id,
                scores=six_scores,
                profile=ctx.active_profile,
                gate_inputs=gate_inputs,
                challenges=ctx.accepted_challenges,
                config=req.config,
                score_overrides=req.score_overrides,
                score_deltas=req.score_deltas,
                estimated_hours_override=req.estimated_hours,
                apply_best_change=req.apply_best_change,
                increment_version=has_explicit_m11_delta,
            ),
            timeout_s=self._config.clients.m11.timeout_s,
        )

        # Label overridden dimensions explicitly on the version card.
        score_labels: dict[DimensionName, ScoreLabel] = {d: "measured" for d in ALL_DIMENSIONS}
        applied_overrides: dict[DimensionName, float] = dict(req.score_overrides)
        for d in req.score_overrides:
            score_labels[d] = "override"
        for d in req.score_deltas:
            score_labels[d] = "delta"
        if req.apply_best_change and ctx.snapshot.verdict.what_would_make_go:
            best = ctx.snapshot.verdict.what_would_make_go[0]
            for d, target_val in best.target_scores.items():
                score_labels[d] = "override"
                applied_overrides[d] = target_val

        now = utc_now_iso()
        ctx.step_hashes = candidate_hashes
        ctx.snapshot.gate_inputs = gate_inputs
        ctx.snapshot.gate_sources = gate_sources
        ctx.snapshot.verdict = verdict_v2
        ctx.snapshot.version = verdict_v2.version
        ctx.snapshot.versions.append(
            RunVersionRecord(
                version=verdict_v2.version,
                created_at=now,
                trigger="whatif",
                verdict=verdict_v2,
                gate_inputs=gate_inputs,
                gate_sources=gate_sources,
                score_labels=score_labels,
                score_overrides=applied_overrides,
                rerun_steps=rerun_steps,
                skipped_steps=skipped_steps,
                step_hashes=dict(candidate_hashes),
            )
        )
        ctx.snapshot.history.append(
            RunHistoryEntry(
                timestamp=now,
                step=ValidateStep.CARD,
                event="whatif_version_created",
                detail=(
                    f"Created version {verdict_v2.version}; "
                    f"rerun={[s.value for s in rerun_steps]}; "
                    f"skipped={[s.value for s in skipped_steps]}"
                ),
                version=verdict_v2.version,
            )
        )
        await self._trace(
            ctx,
            agent="orchestrator_whatif",
            kind="decision",
            tool="m11.whatif",
            inp=req.model_dump(mode="json"),
            out={
                "new_version": verdict_v2.version,
                "rerun_steps": [s.value for s in rerun_steps],
                "skipped_steps": [s.value for s in skipped_steps],
                "score_labels": {k.value: v for k, v in score_labels.items()},
            },
        )
        self._runs.save(ctx)
        return ctx.snapshot.model_copy(deep=True)

    async def _drive_from(self, ctx: MutableRunContext, start_step: ValidateStep) -> RunSnapshot:
        step: ValidateStep | None = start_step
        while step is not None:
            ctx.snapshot.current_step = step
            self._emit_event(
                ctx,
                event_type="state",
                step=step,
                message=f"Entering step '{step.value}'",
            )

            # Enforce budget approval gate before every costly step.
            if self._is_costly_step(ctx, step):
                paused = await self._check_budget_gate(ctx, step)
                if paused:
                    self._runs.save(ctx)
                    return ctx.snapshot.model_copy(deep=True)

            try:
                should_continue = await self._execute_step_with_policy(ctx, step)
            except (
                ClientTimeoutError,
                TimeoutError,
                ClientTransportError,
                InputRejectedError,
                Exception,
            ) as exc:
                ctx.snapshot.status = RunStatus.FAILED
                ctx.snapshot.error = str(exc)
                ctx.snapshot.history.append(
                    RunHistoryEntry(
                        timestamp=utc_now_iso(),
                        step=step,
                        event="step_failed",
                        detail=str(exc),
                    )
                )
                self._emit_event(
                    ctx,
                    event_type="error",
                    step=step,
                    message=str(exc),
                )
                self._runs.save(ctx)
                self._runs.close_subscribers(ctx.snapshot.run_id)
                return ctx.snapshot.model_copy(deep=True)

            if not should_continue:
                self._runs.save(ctx)
                return ctx.snapshot.model_copy(deep=True)

            next_step = self._advance_step(step)
            if next_step is not None:
                ctx.snapshot.history.append(
                    RunHistoryEntry(
                        timestamp=utc_now_iso(),
                        step=step,
                        event="transition",
                        detail=f"{step.value} -> {next_step.value}",
                    )
                )
            step = next_step

        self._emit_event(
            ctx,
            event_type="done",
            step=ValidateStep.CARD,
            message="Validate workflow completed",
        )
        self._runs.save(ctx)
        self._runs.close_subscribers(ctx.snapshot.run_id)
        return ctx.snapshot.model_copy(deep=True)

    @staticmethod
    def _is_costly_step(ctx: MutableRunContext, step: ValidateStep) -> bool:
        if step not in _COSTLY_STEPS:
            return False
        if step == ValidateStep.CHALLENGE and not ctx.request.initial_challenges:
            return False
        return True

    @staticmethod
    def _advance_step(step: ValidateStep) -> ValidateStep | None:
        if step not in VALIDATE_TRANSITIONS:
            raise InvalidRunStateError(f"Invalid workflow state: '{step}'")
        return VALIDATE_TRANSITIONS[step]

    async def _check_budget_gate(self, ctx: MutableRunContext, step: ValidateStep) -> bool:
        """Return True if execution paused awaiting approval for `step`."""
        if ctx.approved_step_once == step:
            # Consume one-time approval so later costly steps still require checks.
            ctx.approved_step_once = None
            await self._trace(
                ctx,
                agent="orchestrator_budget_gate",
                kind="decision",
                tool="m12.approval_check",
                inp={"step": step.value},
                out={"decision": "allow_by_user_approval_once"},
            )
            return False

        policy = self._config.steps.for_step(step)
        spend = ctx.snapshot.spend
        approval = await self._m12.check_approval(
            ApprovalCheckRequest(
                run_id=ctx.snapshot.run_id,
                current_cost_usd=spend.cost_usd,
                current_steps=spend.steps,
                current_tokens=spend.tokens,
                current_pages=spend.pages,
                estimated_next_cost_usd=policy.estimated_cost_usd,
                estimated_next_steps=policy.estimated_steps,
                estimated_next_tokens=policy.estimated_tokens,
                estimated_next_pages=0,
                budget=self._budget,
            ),
            timeout_s=self._config.clients.m12.timeout_s,
        )
        await self._trace(
            ctx,
            agent="orchestrator_budget_gate",
            kind="decision",
            tool="m12.approval_check",
            inp={"step": step.value, "spend": spend.model_dump(mode="json")},
            out=approval.model_dump(mode="json"),
            err=approval.reason if approval.decision == "require_approval" else None,
        )
        if approval.decision == "require_approval":
            self._metrics.inc("orchestrator_budget_pauses_total")
            ctx.snapshot.status = RunStatus.AWAITING_APPROVAL
            ctx.snapshot.pending_approval = ApprovalPrompt(
                step=step,
                projected_cost_usd=approval.projected_cost_usd,
                projected_steps=spend.steps + policy.estimated_steps,
                projected_tokens=spend.tokens + policy.estimated_tokens,
                projected_pages=spend.pages,
                budget_limit_cost_usd=approval.budget_limit_cost_usd,
                exceeded_limits=approval.exceeded_limits,
                reason=approval.reason,
            )
            ctx.snapshot.history.append(
                RunHistoryEntry(
                    timestamp=utc_now_iso(),
                    step=step,
                    event="budget_approval_required",
                    detail=approval.reason,
                )
            )
            self._emit_event(
                ctx,
                event_type="approval_required",
                step=step,
                agent="orchestrator_budget_gate",
                message=approval.reason,
                data={"exceeded_limits": approval.exceeded_limits},
            )
            return True
        return False

    async def _execute_step_with_policy(
        self, ctx: MutableRunContext, step: ValidateStep
    ) -> bool:
        """Run one workflow step under its configured timeout and capped retry policy."""
        handlers: dict[ValidateStep, Callable[[], Awaitable[bool]]] = {
            ValidateStep.INTAKE: lambda: self._step_intake(ctx),
            ValidateStep.EVIDENCE: lambda: self._step_evidence(ctx),
            ValidateStep.SCORERS: lambda: self._step_scorers(ctx),
            ValidateStep.FEATURES: lambda: self._step_features(ctx),
            ValidateStep.VERDICT: lambda: self._step_verdict(ctx),
            ValidateStep.CHALLENGE: lambda: self._step_challenge(ctx),
            ValidateStep.STABILITY: lambda: self._step_stability(ctx),
            ValidateStep.CARD: lambda: self._step_card(ctx),
        }
        policy = self._config.steps.for_step(step)
        max_attempts = 1 + policy.max_retries
        handler = handlers[step]

        for attempt in range(max_attempts):
            t0 = time.perf_counter()
            try:
                result = await asyncio.wait_for(handler(), timeout=policy.timeout_s)
                latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                incurs_challenge_cost = (
                    step != ValidateStep.CHALLENGE or bool(ctx.request.initial_challenges)
                )
                self._record_step_spend(
                    ctx,
                    policy.estimated_cost_usd if incurs_challenge_cost else 0.0,
                    policy.estimated_steps if incurs_challenge_cost else 1,
                    policy.estimated_tokens if incurs_challenge_cost else 0,
                    0,
                )
                self._emit_event(
                    ctx,
                    event_type="spend",
                    step=step,
                    message=f"Completed '{step.value}' (${ctx.snapshot.spend.cost_usd:.4f})",
                    data={"attempt": attempt + 1, "latency_ms": latency_ms},
                )
                return result
            except InputRejectedError:
                raise
            except (ClientTimeoutError, TimeoutError) as exc:
                self._metrics.inc("orchestrator_step_timeouts_total")
                err_msg = f"Step '{step.value}' timed out after {policy.timeout_s}s: {exc}"
                await self._trace(
                    ctx,
                    agent=f"orchestrator_{step.value}",
                    kind="decision",
                    inp={"attempt": attempt + 1},
                    out=None,
                    err=err_msg,
                    retries=attempt,
                )
                if attempt + 1 >= max_attempts:
                    raise ClientTimeoutError(err_msg) from exc
                self._metrics.inc("orchestrator_step_retries_total")
            except (ClientTransportError, RuntimeError, ValueError) as exc:
                err_msg = f"Step '{step.value}' attempt {attempt + 1} failed: {exc}"
                await self._trace(
                    ctx,
                    agent=f"orchestrator_{step.value}",
                    kind="decision",
                    inp={"attempt": attempt + 1},
                    out=None,
                    err=err_msg,
                    retries=attempt,
                )
                if attempt + 1 >= max_attempts:
                    raise
                self._metrics.inc("orchestrator_step_retries_total")

        return False

    async def _step_intake(self, ctx: MutableRunContext) -> bool:
        idea = ctx.request.idea
        rail = await self._m12.check_input(
            InputRailRequest(
                run_id=ctx.snapshot.run_id,
                input_type="idea_text",
                text=f"{idea.name}: {idea.summary} {idea.problem}",
            ),
            timeout_s=self._config.clients.m12.timeout_s,
        )
        await self._trace(
            ctx,
            agent="orchestrator_intake",
            kind="decision",
            tool="m12.input_rail",
            inp={"idea_id": idea.id},
            out=rail.model_dump(mode="json"),
            err=None if rail.allowed else rail.reason,
        )
        if not rail.allowed:
            raise InputRejectedError(rail.reason)

        # U5: ask clarifying question only if missing input could change verdict AND under cap.
        if (
            ctx.estimated_hours is None
            and not ctx.request.skip_clarifying_questions
            and ctx.questions_asked < self._config.workflow.max_clarifying_questions
        ):
            question = ClarifyingQuestion(
                question_id="q_estimated_hours",
                field="estimated_hours",
                prompt="How many build hours is this idea estimated to require?",
                impact_reason=(
                    "Determines whether the M11 feasibility gate passes against available hours."
                ),
                required_for_verdict=True,
            )
            ctx.questions_asked += 1
            ctx.snapshot.status = RunStatus.AWAITING_ANSWER
            ctx.snapshot.pending_questions = [question]
            ctx.snapshot.history.append(
                RunHistoryEntry(
                    timestamp=utc_now_iso(),
                    step=ValidateStep.INTAKE,
                    event="clarifying_question_asked",
                    detail=question.prompt,
                )
            )
            self._metrics.inc("orchestrator_clarifying_questions_total")
            self._emit_event(
                ctx,
                event_type="clarify",
                step=ValidateStep.INTAKE,
                agent="orchestrator_intake",
                message=question.prompt,
                data={"question_id": question.question_id},
            )
            await self._trace(
                ctx,
                agent="orchestrator_intake",
                kind="decision",
                inp={"estimated_hours": None},
                out={
                    "action": "ask_clarifying_question",
                    "question": question.model_dump(mode="json"),
                },
            )
            return False
        return True

    async def _step_evidence(self, ctx: MutableRunContext) -> bool:
        idea = ctx.request.idea
        query = ctx.request.m6_query or f"{idea.name} {idea.summary} {idea.problem}"
        filters = {"niche_tags": idea.niche_tags, "top_k": self._config.clients.m6.top_k or 10}

        self._emit_event(
            ctx,
            event_type="tool_call",
            step=ValidateStep.EVIDENCE,
            agent="orchestrator_evidence",
            tool="m6.search+m7.trend_growth",
            message="Retrieving M6 evidence/cards and M7 niche trend growth",
        )
        evidence, cards, trend = await asyncio.gather(
            self._m6.search(query, filters, timeout_s=self._config.clients.m6.timeout_s),
            self._m6.search_cards(query, filters, timeout_s=self._config.clients.m6.timeout_s),
            self._m7.trend_growth(
                TrendGrowthRequest(
                    run_id=ctx.snapshot.run_id,
                    idea=idea,
                    niche_tags=idea.niche_tags,
                    text=f"{idea.name} {idea.summary}",
                ),
                timeout_s=self._config.clients.m7.timeout_s,
            ),
        )
        ctx.m6_evidence = list(evidence)
        ctx.m6_cards = list(cards)
        ctx.trend = trend
        ctx.snapshot.spend.pages += len(evidence)
        ctx.snapshot.trend_growth = trend.trend_growth
        ctx.snapshot.trend_matched = trend.matched
        ctx.snapshot.trend_niche = trend.niche_name
        ctx.snapshot.trend_status = trend.status

        await self._trace(
            ctx,
            agent="orchestrator_evidence",
            kind="tool_call",
            tool="m6.search+m7.trend_growth",
            inp={"query": query, "niche_tags": idea.niche_tags},
            out={
                "evidence_count": len(evidence),
                "card_count": len(cards),
                "trend_matched": trend.matched,
                "trend_growth": trend.trend_growth,
            },
        )
        return True

    async def _step_scorers(self, ctx: MutableRunContext) -> bool:
        self._emit_event(
            ctx,
            event_type="agent",
            step=ValidateStep.SCORERS,
            agent="m9_validators",
            message="Running M9 validation scorers with M7 trend context",
        )
        trend = ctx.trend
        req = ValidateScoresRequest(
            idea=ctx.request.idea,
            profile=ctx.active_profile,
            run_id=ctx.snapshot.run_id,
            trend_growth=trend.trend_growth if trend else None,
            trend_matched=trend.matched if trend else None,
            trend_niche=trend.niche_name if trend else None,
            trend_status=trend.status if trend else None,
        )
        resp = await self._m9.validate_scores(req, timeout_s=self._config.clients.m9.timeout_s)
        ctx.scores_by_dim = {s.dimension: s for s in resp.scores}
        ctx.abstains = list(resp.abstains)
        await self._trace(
            ctx,
            agent="orchestrator_scorers",
            kind="tool_call",
            tool="m9.validate_scores",
            inp={"trend_growth": req.trend_growth, "trend_matched": req.trend_matched},
            out={
                "scored_dimensions": [s.dimension.value for s in resp.scores],
                "abstains": [a.dimension.value for a in resp.abstains],
            },
        )
        return True

    async def _step_features(self, ctx: MutableRunContext) -> bool:
        hours_source = (
            "clarifying_answer:estimated_hours"
            if "estimated_hours" in ctx.clarifying_answers or (
                ctx.request.estimated_hours is None and ctx.estimated_hours is not None
            )
            else "request.estimated_hours"
        )
        raw_gates, gate_sources = derive_gate_inputs(
            idea=ctx.request.idea,
            m6_evidence=ctx.m6_evidence,
            m6_cards=ctx.m6_cards,
            scores_by_dim=ctx.scores_by_dim,
            estimated_hours=ctx.estimated_hours,
            estimated_hours_source=hours_source,
            policy=self._config.workflow,
        )
        ctx.snapshot.gate_sources = gate_sources
        ctx.step_hashes = build_input_hashes(
            idea=ctx.request.idea,
            m6_query=ctx.request.m6_query,
            profile=ctx.active_profile,
            estimated_hours=ctx.estimated_hours,
            evidence=ctx.m6_evidence,
            trend_growth=ctx.snapshot.trend_growth,
            trend_matched=ctx.snapshot.trend_matched,
        )

        # U10 / Req 2 & 3: if any dimension abstained OR estimated_hours missing -> NO M11 call!
        missing_fields = ["estimated_hours"] if ctx.estimated_hours is None else []
        if ctx.abstains or missing_fields:
            await self._finalize_insufficient_evidence(
                ctx,
                missing_dimensions=[a.dimension for a in ctx.abstains],
                abstain_reasons={a.dimension.value: a.reason for a in ctx.abstains},
                missing_fields=missing_fields,
                gate_sources=gate_sources,
            )
            return False

        ctx.snapshot.gate_inputs = GateInputs.model_validate(raw_gates)
        await self._trace(
            ctx,
            agent="orchestrator_features",
            kind="decision",
            inp={"estimated_hours": ctx.estimated_hours},
            out={
                "gate_inputs": ctx.snapshot.gate_inputs.model_dump(mode="json"),
                "sources": gate_sources,
            },
        )
        return True

    async def _step_verdict(self, ctx: MutableRunContext) -> bool:
        assert ctx.snapshot.gate_inputs is not None
        six_scores = [ctx.scores_by_dim[d] for d in ALL_DIMENSIONS]
        verdict = await self._m11.compute_verdict(
            VerdictRequest(
                idea_id=ctx.request.idea.id,
                version=1,
                run_id=ctx.snapshot.run_id,
                scores=six_scores,
                profile=ctx.active_profile,
                gate_inputs=ctx.snapshot.gate_inputs,
                challenges=[],
            ),
            timeout_s=self._config.clients.m11.timeout_s,
        )
        ctx.snapshot.verdict = verdict
        await self._trace(
            ctx,
            agent="orchestrator_verdict",
            kind="tool_call",
            tool="m11.verdict",
            inp={"gate_inputs": ctx.snapshot.gate_inputs.model_dump(mode="json")},
            out={
                "verdict": verdict.verdict,
                "score": verdict.score,
                "confidence": verdict.confidence,
            },
        )
        return True

    async def _step_challenge(self, ctx: MutableRunContext) -> bool:
        if not ctx.request.initial_challenges:
            await self._trace(
                ctx,
                agent="orchestrator_challenge",
                kind="decision",
                inp={"initial_challenges": 0},
                out={"action": "skipped_none_submitted"},
            )
            return True

        assert ctx.snapshot.gate_inputs is not None
        checked = await self._m12.review_challenges(
            ChallengeCheckRequest(
                run_id=ctx.snapshot.run_id,
                objections=ctx.request.initial_challenges,
                evidence=ctx.m6_evidence,
                use_judge=True,
            ),
            timeout_s=self._config.clients.m12.timeout_s,
        )
        now = utc_now_iso()
        for obj, res in zip(checked.objections, checked.results, strict=True):
            if obj.accepted:
                ctx.accepted_challenges.append(obj)
            else:
                ctx.snapshot.rejected_challenges.append(
                    RejectedChallengeRecord(
                        dimension=obj.dimension,
                        claim=obj.claim,
                        evidence_ids=obj.evidence_ids,
                        reason=res.reason,
                        ts=now,
                    )
                )
        ctx.snapshot.accepted_challenges = list(ctx.accepted_challenges)
        if ctx.accepted_challenges:
            six_scores = [ctx.scores_by_dim[d] for d in ALL_DIMENSIONS]
            ctx.snapshot.verdict = await self._m11.compute_verdict(
                VerdictRequest(
                    idea_id=ctx.request.idea.id,
                    version=1,
                    run_id=ctx.snapshot.run_id,
                    scores=six_scores,
                    profile=ctx.active_profile,
                    gate_inputs=ctx.snapshot.gate_inputs,
                    challenges=ctx.accepted_challenges,
                ),
                timeout_s=self._config.clients.m11.timeout_s,
            )
        await self._trace(
            ctx,
            agent="orchestrator_challenge",
            kind="decision",
            tool="m12.challenge",
            inp={"submitted": len(ctx.request.initial_challenges)},
            out={
                "accepted": len(ctx.accepted_challenges),
                "rejected": len(ctx.snapshot.rejected_challenges),
            },
        )
        return True

    async def _step_stability(self, ctx: MutableRunContext) -> bool:
        verdict = ctx.snapshot.verdict
        assert verdict is not None
        await self._trace(
            ctx,
            agent="orchestrator_stability",
            kind="decision",
            inp={"verdict": verdict.verdict},
            out={
                "stability": verdict.stability,
                "sensitivity": verdict.sensitivity.model_dump(mode="json"),
                "what_would_make_go_count": len(verdict.what_would_make_go),
            },
        )
        return True

    async def _step_card(self, ctx: MutableRunContext) -> bool:
        verdict = ctx.snapshot.verdict
        assert verdict is not None
        now = utc_now_iso()
        ctx.snapshot.version = verdict.version
        ctx.snapshot.status = RunStatus.COMPLETED
        ctx.snapshot.versions.append(
            RunVersionRecord(
                version=verdict.version,
                created_at=now,
                trigger="validate",
                verdict=verdict,
                gate_inputs=ctx.snapshot.gate_inputs,
                gate_sources=dict(ctx.snapshot.gate_sources),
                score_labels={d: "measured" for d in ALL_DIMENSIONS},
                step_hashes=dict(ctx.step_hashes),
            )
        )
        ctx.snapshot.history.append(
            RunHistoryEntry(
                timestamp=now,
                step=ValidateStep.CARD,
                event="verdict_card_created",
                detail=f"Version {verdict.version}: {verdict.verdict} ({verdict.stability})",
                version=verdict.version,
            )
        )
        self._metrics.inc("orchestrator_completed_total")
        self._emit_event(
            ctx,
            event_type="card",
            step=ValidateStep.CARD,
            agent="orchestrator_card",
            message=f"Verdict ready: {verdict.verdict} (score={verdict.score})",
            data={"version": verdict.version, "verdict": verdict.verdict},
        )
        return True

    async def _finalize_insufficient_evidence(
        self,
        ctx: MutableRunContext,
        *,
        missing_dimensions: list[DimensionName],
        abstain_reasons: dict[str, str],
        missing_fields: list[str],
        gate_sources: dict[str, str],
    ) -> RunSnapshot:
        n_sources = len({item.card_id for item in ctx.m6_evidence})
        n_platforms = len({item.source for item in ctx.m6_evidence})
        evidence_gate: dict[str, Any] = {
            "decision": (
                "pass"
                if (
                    n_sources >= self._config.workflow.min_sources
                    and n_platforms >= self._config.workflow.min_platforms
                )
                else "fail"
            ),
            "n_sources": n_sources,
            "n_platforms": n_platforms,
            "min_sources": self._config.workflow.min_sources,
            "min_platforms": self._config.workflow.min_platforms,
        }
        parts: list[str] = []
        if missing_dimensions:
            parts.append(
                "abstained dimension(s): " + ", ".join(d.value for d in missing_dimensions)
            )
        if missing_fields:
            parts.append("missing input(s): " + ", ".join(missing_fields))
        if evidence_gate["decision"] == "fail":
            parts.append(
                f"evidence gate fail (sources={n_sources}/{self._config.workflow.min_sources}, "
                f"platforms={n_platforms}/{self._config.workflow.min_platforms})"
            )

        insuff = InsufficientEvidenceResult(
            reason="INSUFFICIENT_EVIDENCE: " + "; ".join(parts),
            missing_dimensions=missing_dimensions,
            abstain_reasons=abstain_reasons,
            missing_fields=missing_fields,
            evidence_gate=evidence_gate,
            partial_scores=[
                ctx.scores_by_dim[d] for d in ALL_DIMENSIONS if d in ctx.scores_by_dim
            ],
        )
        now = utc_now_iso()
        ctx.snapshot.current_step = ValidateStep.CARD
        ctx.snapshot.status = RunStatus.INSUFFICIENT_EVIDENCE
        ctx.snapshot.missing_fields = list(missing_fields)
        ctx.snapshot.insufficient_evidence = insuff
        ctx.snapshot.gate_sources = dict(gate_sources)
        ctx.snapshot.history.append(
            RunHistoryEntry(
                timestamp=now,
                step=ValidateStep.CARD,
                event="insufficient_evidence",
                detail=insuff.reason,
            )
        )
        self._metrics.inc("orchestrator_insufficient_evidence_total")
        await self._trace(
            ctx,
            agent="orchestrator_u10",
            kind="decision",
            inp={"missing_fields": missing_fields},
            out=insuff.model_dump(mode="json"),
            err=insuff.reason,
        )
        self._emit_event(
            ctx,
            event_type="card",
            step=ValidateStep.CARD,
            agent="orchestrator_u10",
            message=insuff.reason,
            data={"verdict": "INSUFFICIENT_EVIDENCE"},
        )
        self._emit_event(
            ctx,
            event_type="done",
            step=ValidateStep.CARD,
            message="Run ended with INSUFFICIENT_EVIDENCE",
        )
        self._runs.save(ctx)
        self._runs.close_subscribers(ctx.snapshot.run_id)
        return ctx.snapshot.model_copy(deep=True)

    def _require_run(self, run_id: str) -> MutableRunContext:
        ctx = self._runs.get(run_id)
        if ctx is None:
            raise RunNotFoundError(f"Run '{run_id}' not found")
        return ctx

    @staticmethod
    def _record_step_spend(
        ctx: MutableRunContext, cost_usd: float, steps: int, tokens: int, pages: int
    ) -> None:
        ctx.snapshot.spend.cost_usd = round(ctx.snapshot.spend.cost_usd + cost_usd, 6)
        ctx.snapshot.spend.steps += steps
        ctx.snapshot.spend.tokens += tokens
        ctx.snapshot.spend.pages += pages

    def _emit_event(
        self,
        ctx: MutableRunContext,
        *,
        event_type: Any,
        step: ValidateStep | None,
        message: str,
        agent: str | None = None,
        tool: str | None = None,
        data: dict[str, Any] | None = None,
    ) -> None:
        self._runs.append_event(
            ctx.snapshot.run_id,
            event_type=event_type,
            step=step,
            message=message,
            spend=ctx.snapshot.spend,
            agent=agent,
            tool=tool,
            data=data,
        )

    async def _trace(
        self,
        ctx: MutableRunContext,
        *,
        agent: str,
        kind: Any,
        tool: str | None = None,
        inp: Any = None,
        out: Any = None,
        err: str | None = None,
        retries: int = 0,
    ) -> None:
        step_id = ctx.step_counter
        ctx.step_counter += 1
        rec = TraceRecord(
            run_id=ctx.snapshot.run_id,
            step_id=step_id,
            parent_step=None,
            agent=agent,
            kind=kind,
            tool=tool,
            input=inp,
            output=out,
            retries=retries,
            error=err,
            ts=utc_now_iso(),
        )
        ctx.snapshot.trace_ids.append(f"{ctx.snapshot.run_id}:{step_id}")
        try:
            await self._m13.trace(rec, timeout_s=self._config.clients.m13.timeout_s)
        except Exception:
            # Best-effort tracing should not crash workflow state progression.
            pass
