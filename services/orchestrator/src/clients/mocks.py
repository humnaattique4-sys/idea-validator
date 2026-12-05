"""Deterministic mocks for M6, M7, M9, M11, M12, M13, and Discover stub workflow."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable
from typing import Any

from services.orchestrator.src.clients.protocols import ClientTimeoutError
from shared.schemas import (
    ALL_DIMENSIONS,
    FIRST_FIVE_DIMENSIONS,
    AbstainResult,
    ApprovalCheckRequest,
    ApprovalCheckResponse,
    BudgetConfig,
    ChallengeCheckRequest,
    ChallengeCheckResponse,
    ChallengeObjection,
    ClaimCheckResult,
    DimensionName,
    DimensionScore,
    DiscoverRequest,
    DiscoverStubResponse,
    EvidenceItem,
    GateDecision,
    GateResults,
    IdeaCard,
    InputRailRequest,
    InputRailResponse,
    SensitivitySummary,
    StabilityLabel,
    ThresholdSnapshot,
    TraceRecord,
    TrendGrowthRequest,
    TrendGrowthResponse,
    U8ChallengeRequest,
    U8ChallengeResponse,
    ValidateScoresRequest,
    ValidateScoresResponse,
    Verdict,
    VerdictLabel,
    VerdictRequest,
    VerdictVersions,
    WhatIfRequest,
    WhatIfSuggestion,
)

_WEIGHT_PRESETS: dict[str, dict[DimensionName, float]] = {
    "startup": {
        DimensionName.DEMAND_PAIN: 25.0,
        DimensionName.COMPETITION: 20.0,
        DimensionName.DIFFERENTIATION: 20.0,
        DimensionName.FEASIBILITY: 15.0,
        DimensionName.RISK: 15.0,
        DimensionName.LEARNING: 5.0,
    },
    "portfolio": {
        DimensionName.DEMAND_PAIN: 15.0,
        DimensionName.COMPETITION: 15.0,
        DimensionName.DIFFERENTIATION: 15.0,
        DimensionName.FEASIBILITY: 25.0,
        DimensionName.RISK: 10.0,
        DimensionName.LEARNING: 20.0,
    },
    "course_project": {
        DimensionName.DEMAND_PAIN: 10.0,
        DimensionName.COMPETITION: 10.0,
        DimensionName.DIFFERENTIATION: 15.0,
        DimensionName.FEASIBILITY: 35.0,
        DimensionName.RISK: 10.0,
        DimensionName.LEARNING: 20.0,
    },
}


def default_fixture_cards() -> list[IdeaCard]:
    """Return representative M6 IdeaCards linked to fixture evidence."""
    return [
        IdeaCard(
            id="card_hn_01",
            name="ClinicExportPro",
            summary="Manual CSV export helper for outpatient clinic spreadsheets.",
            problem="Manual export workflows fail on CSV formatting.",
            customer="Clinic admins",
            niche_tags=["devtools", "healthcare"],
            stage="launched",
            funding_usd=None,
            source="hackernews",
            url="https://news.ycombinator.com/item?id=1001",
            published_at="2026-10-01",
            fetched_at="2026-10-01",
            text="Manual export workflows take 20 minutes and fail on CSV formatting.",
        ),
        IdeaCard(
            id="card_gh_02",
            name="BashSyncer",
            summary="CLI script sync for dev teams.",
            problem="Users still build brittle bash scripts.",
            customer="Developers",
            niche_tags=["devtools"],
            stage="launched",
            funding_usd=None,
            source="github",
            url="https://github.com/example/repo/issues/42",
            published_at="2026-11-12",
            fetched_at="2026-11-12",
            text="Users still build brittle bash scripts because existing tools lack sync.",
        ),
        IdeaCard(
            id="card_rd_03",
            name="SchemaGuard",
            summary="FastAPI schema checker for small clinics.",
            problem="Spreadsheet imports break downstream billing.",
            customer="Small clinics",
            niche_tags=["devtools"],
            stage="seed",
            funding_usd=50000,
            source="reddit",
            url="https://reddit.com/r/devtools/comments/abc123",
            published_at="2026-11-20",
            fetched_at="2026-11-20",
            text="Two small competitors exist without funding; FastAPI MVP takes ~110 hours.",
        ),
        IdeaCard(
            id="card_ph_04",
            name="LocalAuthBox",
            summary="Standard OAuth login with local exports.",
            problem="PII risk in cloud exports.",
            customer="Teams",
            niche_tags=["devtools"],
            stage="launched",
            funding_usd=None,
            source="producthunt",
            url="https://www.producthunt.com/posts/example-tool",
            published_at="2026-11-25",
            fetched_at="2026-11-25",
            text="Standard OAuth login with local exports avoids sensitive PII risks.",
        ),
    ]


def default_fixture_evidence() -> list[EvidenceItem]:
    """Return representative multi-platform M6 EvidenceItems across 4 cards & 4 platforms."""
    return [
        EvidenceItem(
            evidence_id="card_hn_01#c0",
            card_id="card_hn_01",
            quote="Manual export workflows take 20 minutes and fail on CSV formatting.",
            source="hackernews",
            url="https://news.ycombinator.com/item?id=1001",
            retrieved_at="2026-10-01T10:00:00Z",
        ),
        EvidenceItem(
            evidence_id="card_gh_02#c1",
            card_id="card_gh_02",
            quote="Users still build brittle bash scripts because existing tools lack sync.",
            source="github",
            url="https://github.com/example/repo/issues/42",
            retrieved_at="2026-11-12T10:00:00Z",
        ),
        EvidenceItem(
            evidence_id="card_rd_03#c0",
            card_id="card_rd_03",
            quote="Two small competitors exist without funding; FastAPI MVP takes ~110 hours.",
            source="reddit",
            url="https://reddit.com/r/devtools/comments/abc123",
            retrieved_at="2026-11-20T10:00:00Z",
        ),
        EvidenceItem(
            evidence_id="card_ph_04#c0",
            card_id="card_ph_04",
            quote="Standard OAuth login with local exports avoids sensitive PII risks.",
            source="producthunt",
            url="https://www.producthunt.com/posts/example-tool",
            retrieved_at="2026-11-25T10:00:00Z",
        ),
    ]


class StubDiscoverWorkflow:
    """Clean Discover stub behind the DiscoverWorkflow Protocol until M8 is built."""

    async def discover(self, request: DiscoverRequest) -> DiscoverStubResponse:
        del request
        return DiscoverStubResponse(
            status="not_implemented",
            workflow="discover",
            detail=(
                "Discover workflow is not implemented yet because M8 Idea Generator agents "
                "have not been built."
            ),
        )


class MockM6Client:
    """Mock M6 Knowledge Base client supporting scripted failures and delays."""

    def __init__(
        self,
        evidence: list[EvidenceItem] | None = None,
        cards: list[IdeaCard] | None = None,
        responses: list[list[EvidenceItem] | Exception] | None = None,
        delay_s: float = 0.0,
    ) -> None:
        self._evidence = list(evidence) if evidence is not None else default_fixture_evidence()
        self._cards = list(cards) if cards is not None else default_fixture_cards()
        self._responses = list(responses or [])
        self._delay_s = delay_s
        self.calls: list[tuple[str, dict[str, Any] | None]] = []
        self.card_calls: list[tuple[str, dict[str, Any] | None]] = []

    async def search(
        self,
        query: str,
        filters: dict[str, Any] | None = None,
        *,
        timeout_s: float | None = None,
    ) -> list[EvidenceItem]:
        del timeout_s
        self.calls.append((query, filters))
        if self._delay_s > 0:
            await asyncio.sleep(self._delay_s)
        if self._responses:
            nxt = self._responses.pop(0)
            if isinstance(nxt, Exception):
                raise nxt
            return list(nxt)
        return list(self._evidence)

    async def search_cards(
        self,
        query: str,
        filters: dict[str, Any] | None = None,
        *,
        timeout_s: float | None = None,
    ) -> list[IdeaCard]:
        del timeout_s
        self.card_calls.append((query, filters))
        return list(self._cards)


class MockM7Client:
    """Mock M7 Trend Analyst client."""

    def __init__(
        self,
        response: TrendGrowthResponse | None = None,
        raise_exc: Exception | None = None,
    ) -> None:
        self._response = response or TrendGrowthResponse(
            run_id="mock_m7",
            matched=True,
            trend_growth=0.31,
            niche_id="niche_devtools",
            niche_name="Devtools CSV Automation",
            status="rising",
            card_ids=["card_hn_01", "card_gh_02"],
            reason="Matched Devtools CSV Automation with rising slope.",
        )
        self._raise_exc = raise_exc
        self.calls: list[TrendGrowthRequest] = []

    async def trend_growth(
        self,
        request: TrendGrowthRequest,
        *,
        timeout_s: float | None = None,
    ) -> TrendGrowthResponse:
        del timeout_s
        self.calls.append(request)
        if self._raise_exc is not None:
            raise self._raise_exc
        return self._response.model_copy(update={"run_id": request.run_id})


class MockM9Client:
    """Mock M9 Validation Agents client supporting six scores, abstains, and feature scenarios."""

    def __init__(
        self,
        *,
        abstain_dimensions: list[DimensionName] | None = None,
        score_overrides: dict[DimensionName, float] | None = None,
        confidence: float = 0.82,
        risk_blocker_reason: str | None = None,
        duplicate_feature: str | None = None,
        raise_sequence: list[Exception | None] | None = None,
        delay_s: float = 0.0,
        custom_handler: Callable[[ValidateScoresRequest], ValidateScoresResponse] | None = None,
    ) -> None:
        self._abstain_dims = set(abstain_dimensions or [])
        self._score_overrides = dict(score_overrides or {})
        self._confidence = confidence
        self._risk_blocker_reason = risk_blocker_reason
        self._duplicate_feature = duplicate_feature
        self._raise_sequence = list(raise_sequence or [])
        self._delay_s = delay_s
        self._custom_handler = custom_handler
        self.calls: list[ValidateScoresRequest] = []

    async def validate_scores(
        self,
        request: ValidateScoresRequest,
        *,
        timeout_s: float | None = None,
    ) -> ValidateScoresResponse:
        del timeout_s
        self.calls.append(request)
        if self._delay_s > 0:
            await asyncio.sleep(self._delay_s)
        if self._raise_sequence:
            exc = self._raise_sequence.pop(0)
            if exc is not None:
                raise exc
        if self._custom_handler is not None:
            return self._custom_handler(request)

        scores: list[DimensionScore] = []
        abstains: list[AbstainResult] = []
        avail = request.profile.hours_per_week * request.profile.weeks_available * (
            request.profile.team_size
        )
        skill_overlap = 1.0 if request.profile.skills else 0.5
        feas_default = 4.2 if avail >= 120.0 else 2.2
        learn_default = round(min(5.0, 2.5 + skill_overlap * 1.5), 2)

        default_scores: dict[DimensionName, float] = {
            DimensionName.DEMAND_PAIN: 4.0,
            DimensionName.COMPETITION: 3.5,
            DimensionName.DIFFERENTIATION: 3.8,
            DimensionName.FEASIBILITY: feas_default,
            DimensionName.RISK: 4.0,
            DimensionName.LEARNING: learn_default,
        }

        for dim in ALL_DIMENSIONS:
            if dim in self._abstain_dims:
                abstains.append(
                    AbstainResult(
                        dimension=dim,
                        reason=f"Insufficient evidence retrieved for {dim.value}",
                        missing=["retrieved_evidence"],
                    )
                )
                continue

            features: dict[str, Any]
            reason: str
            if dim == DimensionName.DEMAND_PAIN:
                features = {
                    "n_sources": 4,
                    "n_platforms": 4,
                    "complaint_count": 3,
                    "trend_growth": request.trend_growth,
                }
                reason = "Recurring demand evidenced in [card_hn_01#c0, card_gh_02#c1]."
            elif dim == DimensionName.COMPETITION:
                features = {
                    "competitor_count": 2,
                    "funded_competitor_count": 1,
                    "market_saturation": 0.13,
                    "incumbent_strength": 0.2,
                }
                if self._duplicate_feature is not None:
                    features["duplicate_product"] = self._duplicate_feature
                reason = "Manageable competition noted in [card_rd_03#c0]."
            elif dim == DimensionName.DIFFERENTIATION:
                features = {
                    "feature_gap_count": 2,
                    "overlap_ratio": 0.25,
                    "unique_pain_count": 2,
                    "workflow_delta": 0.75,
                }
                if self._duplicate_feature is not None:
                    features["duplicate_product"] = self._duplicate_feature
                reason = "Clear schema validation gap cited from [card_hn_01#c0]."
            elif dim == DimensionName.FEASIBILITY:
                features = {
                    "estimated_hours": 110.0,
                    "available_hours": avail,
                    "skill_match_ratio": skill_overlap,
                    "compute_fit": 1.0,
                }
                reason = f"Fits student profile ({avail}h available) per [card_rd_03#c0]."
            elif dim == DimensionName.RISK:
                if self._risk_blocker_reason is not None:
                    features = {
                        "legal_flag_count": 1,
                        "safety_concern_count": 0,
                        "privacy_exposure": 0.5,
                        "platform_dependency_score": 0.0,
                        "risk_blocker": self._risk_blocker_reason,
                    }
                    reason = self._risk_blocker_reason
                else:
                    features = {
                        "legal_flag_count": 0,
                        "safety_concern_count": 0,
                        "privacy_exposure": 0.0,
                        "platform_dependency_score": 0.0,
                    }
                    reason = "No legal or safety blockers found in [card_ph_04#c0]."
            else:
                features = {
                    "target_skill_overlap": skill_overlap,
                    "portfolio_novelty": 0.8,
                    "complexity_fit": 0.85,
                    "domain_interest_match": 0.9,
                }
                reason = "Strong portfolio skill match cited from [card_gh_02#c1]."

            scores.append(
                DimensionScore(
                    dimension=dim,
                    score=self._score_overrides.get(dim, default_scores[dim]),
                    confidence=self._confidence,
                    evidence_ids=["card_hn_01#c0"],
                    features=features,
                    reason=reason,
                    rubric_version=f"{dim.value}@v1",
                    model="scorer-lora@v2",
                )
            )

        return ValidateScoresResponse(
            run_id=request.run_id,
            idea_id=request.idea.id,
            scores=scores,
            abstains=abstains,
            injection_flags=[],
        )


class MockM11Client:
    """Deterministic self-contained mock M11 Verdict Engine implementing Section 5 rules."""

    def __init__(self) -> None:
        self.verdict_calls: list[VerdictRequest] = []
        self.whatif_calls: list[WhatIfRequest] = []

    async def compute_verdict(
        self,
        request: VerdictRequest,
        *,
        timeout_s: float | None = None,
    ) -> Verdict:
        del timeout_s
        self.verdict_calls.append(request)
        return self._eval(request)

    async def compute_whatif(
        self,
        request: WhatIfRequest,
        *,
        timeout_s: float | None = None,
    ) -> Verdict:
        del timeout_s
        self.whatif_calls.append(request)
        scores_by_dim = {s.dimension: s.model_copy(deep=True) for s in request.scores}
        for dim, val in request.score_overrides.items():
            scores_by_dim[dim].score = val
        for dim, delta in request.score_deltas.items():
            scores_by_dim[dim].score = max(
                0.0, min(5.0, round(scores_by_dim[dim].score + delta, 3))
            )
        gate_inputs = request.gate_inputs.model_copy()
        if request.estimated_hours_override is not None:
            gate_inputs.estimated_hours = request.estimated_hours_override
        new_version = request.version + 1 if request.increment_version else request.version

        if request.apply_best_change:
            baseline = self._eval(
                VerdictRequest(
                    idea_id=request.idea_id,
                    version=request.version,
                    run_id=request.run_id,
                    scores=list(scores_by_dim.values()),
                    profile=request.profile,
                    gate_inputs=gate_inputs,
                    challenges=request.challenges,
                    config=request.config,
                )
            )
            if baseline.what_would_make_go:
                best = baseline.what_would_make_go[0]
                for dim, target_val in best.target_scores.items():
                    scores_by_dim[dim].score = target_val

        req2 = VerdictRequest(
            idea_id=request.idea_id,
            version=new_version,
            run_id=request.run_id,
            scores=[scores_by_dim[d] for d in ALL_DIMENSIONS],
            profile=request.profile,
            gate_inputs=gate_inputs,
            challenges=request.challenges,
            config=request.config,
        )
        return self._eval(req2)

    @staticmethod
    def _eval(request: VerdictRequest) -> Verdict:
        cfg = request.config
        weights = (cfg.weights if cfg and cfg.weights else None) or dict(
            _WEIGHT_PRESETS[request.profile.goal]
        )
        t_go = cfg.T_go if cfg and cfg.T_go is not None else 70.0
        t_no = cfg.T_no if cfg and cfg.T_no is not None else 50.0
        floor = cfg.floor if cfg and cfg.floor is not None else 1.5
        per_person = (
            cfg.hours_per_week_is_per_person
            if cfg and cfg.hours_per_week_is_per_person is not None
            else True
        )

        # Apply accepted challenge deductions before gates and scoring.
        adjusted: dict[DimensionName, DimensionScore] = {
            s.dimension: s.model_copy(deep=True) for s in request.scores
        }
        penalties: dict[DimensionName, float] = {d: 0.0 for d in ALL_DIMENSIONS}
        for ch in request.challenges:
            if ch.accepted and ch.evidence_ids:
                if penalties[ch.dimension] < 1.0:
                    delta = min(0.5, 1.0 - penalties[ch.dimension])
                    penalties[ch.dimension] += delta
                    adjusted[ch.dimension].score = max(
                        0.0, round(adjusted[ch.dimension].score - delta, 3)
                    )
                adjusted[ch.dimension].confidence = max(
                    0.0, round(adjusted[ch.dimension].confidence - 0.1, 3)
                )

        ev_pass = request.gate_inputs.n_sources >= 3 and request.gate_inputs.n_platforms >= 2
        mult = request.profile.team_size if per_person else 1
        avail_hours = request.profile.hours_per_week * request.profile.weeks_available * mult
        feas_pass = request.gate_inputs.estimated_hours <= avail_hours
        risk_pass = request.gate_inputs.risk_blocker is None
        diff_score = adjusted[DimensionName.DIFFERENTIATION].score
        dup_pass = request.gate_inputs.duplicate_product is None or diff_score >= 3.0

        def _gate_dec(ok: bool) -> GateDecision:
            return "pass" if ok else "fail"

        gates = GateResults(
            evidence=_gate_dec(ev_pass),
            feasibility=_gate_dec(feas_pass),
            risk=_gate_dec(risk_pass),
            duplicate=_gate_dec(dup_pass),
        )

        weighted = round(sum(weights[d] * adjusted[d].score for d in ALL_DIMENSIONS) / 5.0, 2)
        mean_conf = sum(adjusted[d].confidence for d in ALL_DIMENSIONS) / 6.0
        conf = round(0.7 * mean_conf + 0.3 * min(1.0, request.gate_inputs.n_sources / 5.0), 3)

        weakest = min(FIRST_FIVE_DIMENSIONS, key=lambda d: adjusted[d].score)
        floor_breach = any(adjusted[d].score < floor for d in FIRST_FIVE_DIMENSIONS)

        if not ev_pass or conf < 0.5:
            verdict_label: VerdictLabel = "INSUFFICIENT_EVIDENCE"
        elif not feas_pass or not risk_pass or not dup_pass:
            verdict_label = "NO-GO"
        elif weighted >= t_go and not floor_breach:
            verdict_label = "GO"
        elif weighted >= t_no or floor_breach:
            verdict_label = "PIVOT"
        else:
            verdict_label = "NO-GO"

        suggestions: list[WhatIfSuggestion] = []
        if verdict_label != "GO" and ev_pass and feas_pass and risk_pass and dup_pass:
            target = min(5.0, round(max(floor + 0.5, adjusted[weakest].score + 1.0), 2))
            sim_scores = dict(adjusted)
            sim_scores[weakest] = adjusted[weakest].model_copy(update={"score": target})
            new_w = round(sum(weights[d] * sim_scores[d].score for d in ALL_DIMENSIONS) / 5.0, 2)
            suggestions.append(
                WhatIfSuggestion(
                    change=f"Improve {weakest.value} to {target}",
                    new_score=new_w,
                    new_verdict="GO" if new_w >= t_go else "PIVOT",
                    dimension=weakest,
                    delta=round(target - adjusted[weakest].score, 2),
                    new_dimension_score=target,
                    new_stability="STABLE",
                    target_scores={weakest: target},
                )
            )

        stability: StabilityLabel = "STABLE"
        if verdict_label == "GO" and weighted - t_go < 2.5:
            stability = "BORDERLINE"

        return Verdict(
            idea_id=request.idea_id,
            version=request.version,
            run_id=request.run_id,
            verdict=verdict_label,
            stability=stability,
            score=weighted,
            confidence=conf,
            gates=gates,
            weights={d.value: weights[d] for d in ALL_DIMENSIONS},
            thresholds=ThresholdSnapshot(T_go=t_go, T_no=t_no, floor=floor),
            scores=[adjusted[d] for d in ALL_DIMENSIONS],
            weakest_dimension=weakest,
            what_would_make_go=suggestions,
            sensitivity=SensitivitySummary(runs=14, flipped=1 if stability == "BORDERLINE" else 0),
            versions=VerdictVersions(
                engine="m11@v1",
                rubrics="r1",
                profile_weights=(
                    cfg.profile_weights_version if cfg and cfg.profile_weights_version else "w1"
                ),
            ),
            gate_reasons={},
            verdict_reason=f"{verdict_label} (score {weighted}, conf {conf})",
        )


class MockM12Client:
    """Mock M12 Critic enforcing <= cap boundary rule and evidence-backed challenges."""

    def __init__(
        self,
        budget: BudgetConfig | None = None,
        min_overlap: float = 0.2,
        reject_input: bool = False,
    ) -> None:
        self._budget = budget or BudgetConfig(
            max_cost_usd=0.50, max_steps=40, max_tokens=40000, max_pages=30
        )
        self._min_overlap = min_overlap
        self._reject_input = reject_input
        self.input_checks: list[InputRailRequest] = []
        self.approval_checks: list[ApprovalCheckRequest] = []
        self.challenge_checks: list[ChallengeCheckRequest] = []

    async def check_input(
        self,
        request: InputRailRequest,
        *,
        timeout_s: float | None = None,
    ) -> InputRailResponse:
        del timeout_s
        self.input_checks.append(request)
        if self._reject_input or not request.text.strip():
            return InputRailResponse(
                run_id=request.run_id,
                allowed=False,
                action="reject",
                sanitized_text="",
                reason="Rejected empty or policy-violating input",
                flags=["rejected"],
            )
        return InputRailResponse(
            run_id=request.run_id,
            allowed=True,
            action="allow",
            sanitized_text=request.text.strip(),
            reason="Input accepted",
            flags=[],
        )

    async def check_approval(
        self,
        request: ApprovalCheckRequest,
        *,
        timeout_s: float | None = None,
    ) -> ApprovalCheckResponse:
        del timeout_s
        self.approval_checks.append(request)
        budget = request.budget or self._budget
        proj_cost = round(request.current_cost_usd + request.estimated_next_cost_usd, 6)
        proj_steps = request.current_steps + request.estimated_next_steps
        proj_tokens = request.current_tokens + request.estimated_next_tokens
        proj_pages = request.current_pages + request.estimated_next_pages

        # Boundary rule: equal to max is allow (> triggers require_approval).
        exceeded: list[str] = []
        if proj_cost > budget.max_cost_usd:
            exceeded.append(f"cost_usd ({proj_cost:.4f} > {budget.max_cost_usd:.4f})")
        if proj_steps > budget.max_steps:
            exceeded.append(f"steps ({proj_steps} > {budget.max_steps})")
        if proj_tokens > budget.max_tokens:
            exceeded.append(f"tokens ({proj_tokens} > {budget.max_tokens})")
        if proj_pages > budget.max_pages:
            exceeded.append(f"pages ({proj_pages} > {budget.max_pages})")

        decision = "require_approval" if exceeded else "allow"
        return ApprovalCheckResponse(
            run_id=request.run_id,
            decision=decision,
            current_cost_usd=request.current_cost_usd,
            estimated_next_cost_usd=request.estimated_next_cost_usd,
            projected_cost_usd=proj_cost,
            budget_limit_cost_usd=budget.max_cost_usd,
            exceeded_limits=exceeded,
            reason=(
                f"Projected cost ${proj_cost:.4f} exceeds cap: " + ", ".join(exceeded)
                if exceeded
                else f"Within budget (${proj_cost:.4f} <= ${budget.max_cost_usd:.4f})"
            ),
        )

    async def review_challenges(
        self,
        request: ChallengeCheckRequest,
        *,
        timeout_s: float | None = None,
    ) -> ChallengeCheckResponse:
        del timeout_s
        self.challenge_checks.append(request)
        by_id = {e.evidence_id: e for e in request.evidence}
        objections: list[ChallengeObjection] = []
        results: list[ClaimCheckResult] = []
        for idx, obj in enumerate(request.objections):
            ids = list(dict.fromkeys(obj.evidence_ids))
            if not ids:
                results.append(
                    ClaimCheckResult(
                        claim_id=f"c_{idx}",
                        claim=obj.claim,
                        supported=False,
                        reason="Rejected: no evidence_ids cited",
                        quote_overlap=0.0,
                    )
                )
                objections.append(
                    ChallengeObjection(
                        dimension=obj.dimension, claim=obj.claim, evidence_ids=[], accepted=False
                    )
                )
                continue
            invented = [eid for eid in ids if eid not in by_id]
            if invented:
                results.append(
                    ClaimCheckResult(
                        claim_id=f"c_{idx}",
                        claim=obj.claim,
                        supported=False,
                        reason=f"Rejected: invented evidence_id(s) {', '.join(invented)}",
                        valid_evidence_ids=[eid for eid in ids if eid in by_id],
                        invented_evidence_ids=invented,
                        quote_overlap=0.0,
                    )
                )
                objections.append(
                    ChallengeObjection(
                        dimension=obj.dimension,
                        claim=obj.claim,
                        evidence_ids=ids,
                        accepted=False,
                    )
                )
                continue
            claim_toks = set(re.findall(r"[a-z0-9]{3,}", obj.claim.lower()))
            quote_toks = set(
                re.findall(r"[a-z0-9]{3,}", " ".join(by_id[eid].quote for eid in ids).lower())
            )
            overlap = round(len(claim_toks & quote_toks) / max(1, len(claim_toks)), 3)
            supported = overlap >= self._min_overlap
            results.append(
                ClaimCheckResult(
                    claim_id=f"c_{idx}",
                    claim=obj.claim,
                    supported=supported,
                    reason=(
                        f"Accepted (quote overlap {overlap:.2f})"
                        if supported
                        else f"Rejected: insufficient quote overlap ({overlap:.2f})"
                    ),
                    valid_evidence_ids=ids,
                    quote_overlap=overlap,
                )
            )
            objections.append(
                ChallengeObjection(
                    dimension=obj.dimension,
                    claim=obj.claim,
                    evidence_ids=ids,
                    accepted=supported,
                )
            )
        return ChallengeCheckResponse(
            run_id=request.run_id, objections=objections, results=results
        )

    async def challenge_claim(
        self,
        request: U8ChallengeRequest,
        *,
        timeout_s: float | None = None,
    ) -> U8ChallengeResponse:
        checked = await self.review_challenges(
            ChallengeCheckRequest(
                run_id=request.run_id,
                objections=[
                    {
                        "dimension": DimensionName.COMPETITION,
                        "claim": request.claim.claim,
                        "evidence_ids": request.claim.evidence_ids,
                    }
                ],
                evidence=request.evidence,
                use_judge=request.use_judge,
            ),
            timeout_s=timeout_s,
        )
        res = checked.results[0]
        return U8ChallengeResponse(
            run_id=request.run_id,
            decision="defend" if res.supported else "remove",
            supported=res.supported,
            reason=res.reason,
            valid_evidence_ids=res.valid_evidence_ids,
            invented_evidence_ids=res.invented_evidence_ids,
        )


class MockM13Client:
    """In-memory mock M13 trace collector."""

    def __init__(self) -> None:
        self.records: list[TraceRecord] = []

    async def trace(
        self,
        record: TraceRecord,
        *,
        timeout_s: float | None = None,
    ) -> None:
        del timeout_s
        self.records.append(TraceRecord.model_validate(record.model_dump()))


def make_timeout_error(msg: str = "Simulated timeout") -> ClientTimeoutError:
    """Helper factory for timeout tests."""
    return ClientTimeoutError(msg)
