"""Unit tests for M3 Orchestrator state machine, budgets, gate derivation, and U4-U10 flows."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from services.orchestrator.src.clients import (
    ClientTransportError,
    MockM6Client,
    MockM7Client,
    MockM9Client,
    MockM11Client,
    MockM12Client,
    MockM13Client,
    make_timeout_error,
)
from services.orchestrator.src.repositories import (
    MetricsRepository,
    OrchestratorConfig,
    OrchestratorConfigRepository,
    RunRepository,
)
from services.orchestrator.src.services import (
    VALIDATE_TRANSITIONS,
    InputRejectedError,
    ValidateOrchestrator,
)
from shared.schemas import (
    AnswerRequest,
    ApprovalDecisionRequest,
    BudgetConfig,
    ChallengeRunRequest,
    DimensionName,
    EvidenceItem,
    IdeaCard,
    RunStatus,
    SkepticObjectionInput,
    StudentProfile,
    TrendGrowthResponse,
    ValidateRequest,
    ValidateStep,
    WhatIfRunRequest,
)


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def _load_cfg() -> tuple[OrchestratorConfig, BudgetConfig]:
    repo = OrchestratorConfigRepository(
        orchestrator_config_path=_repo_root() / "config" / "orchestrator.yaml",
        budgets_config_path=_repo_root() / "config" / "budgets.yaml",
    )
    return repo.load()


def _sample_idea(*, name: str = "InvoiceValidator", card_id: str = "idea_own_1") -> IdeaCard:
    return IdeaCard(
        id=card_id,
        name=name,
        summary="Automated CSV schema check before billing imports using Python and FastAPI.",
        problem="CSV formatting errors break clinic billing imports.",
        customer="Outpatient clinic admins",
        niche_tags=["devtools", "healthcare"],
        stage="unknown",
        funding_usd=None,
        source="user",
        url="https://example.org/ideas/invoice-validator",
        published_at="2026-11-01",
        fetched_at="2026-11-15",
        text="FastAPI schema checker with audit trail.",
    )


def _sample_profile(hours_per_week: float = 12.0) -> StudentProfile:
    return StudentProfile.model_validate(
        {
            "user_id": "u_12",
            "skills": ["python", "fastapi"],
            "hours_per_week": hours_per_week,
            "weeks_available": 10,
            "team_size": 2,
            "compute": "laptop",
            "goal": "portfolio",
            "interests": ["devtools", "healthcare"],
        }
    )


def _make_orchestrator(
    *,
    m6: MockM6Client | None = None,
    m7: MockM7Client | None = None,
    m9: MockM9Client | None = None,
    m11: MockM11Client | None = None,
    m12: MockM12Client | None = None,
    budget_override: BudgetConfig | None = None,
    config_override: OrchestratorConfig | None = None,
) -> tuple[
    ValidateOrchestrator,
    RunRepository,
    MetricsRepository,
    MockM6Client,
    MockM7Client,
    MockM9Client,
    MockM11Client,
    MockM12Client,
    MockM13Client,
]:
    cfg, default_budget = _load_cfg()
    use_cfg = config_override or cfg
    use_budget = budget_override or default_budget
    runs = RunRepository()
    metrics = MetricsRepository()
    c6 = m6 or MockM6Client()
    c7 = m7 or MockM7Client()
    c9 = m9 or MockM9Client()
    c11 = m11 or MockM11Client()
    c12 = m12 or MockM12Client(budget=use_budget)
    c13 = MockM13Client()
    orch = ValidateOrchestrator(
        config=use_cfg,
        budget=use_budget,
        runs=runs,
        metrics=metrics,
        m6=c6,
        m7=c7,
        m9=c9,
        m11=c11,
        m12=c12,
        m13=c13,
    )
    return orch, runs, metrics, c6, c7, c9, c11, c12, c13


def test_every_state_transition_gate_provenance_and_m13_traces() -> None:
    orch, runs, metrics, m6, m7, m9, m11, _, m13 = _make_orchestrator()
    snap = asyncio.run(
        orch.start_validate(
            ValidateRequest(
                run_id="run_happy_1",
                idea=_sample_idea(),
                profile=_sample_profile(),
                estimated_hours=90.0,
            )
        )
    )

    assert snap.status == RunStatus.COMPLETED
    assert snap.current_step == ValidateStep.CARD
    assert snap.version == 1
    assert snap.verdict is not None
    assert snap.verdict.verdict == "GO"
    assert snap.gate_inputs is not None
    assert snap.gate_inputs.n_sources == 4
    assert snap.gate_inputs.n_platforms == 4
    assert snap.gate_inputs.estimated_hours == 90.0
    assert snap.gate_inputs.risk_blocker is None
    assert snap.gate_inputs.duplicate_product is None

    # Every gate input field has an explicit source recorded.
    assert set(snap.gate_sources.keys()) == {
        "n_sources",
        "n_platforms",
        "estimated_hours",
        "risk_blocker",
        "duplicate_product",
    }

    # All explicit state machine transitions occurred in order.
    transitions = [h.detail for h in snap.history if h.event == "transition"]
    expected = [
        f"{src.value} -> {dst.value}"
        for src, dst in VALIDATE_TRANSITIONS.items()
        if dst is not None
    ]
    assert transitions == expected

    # M7 trend passed to M9 and M11 called once with 6 scores.
    assert len(m6.calls) == 1
    assert len(m7.calls) == 1
    assert len(m9.calls) == 1
    assert m9.calls[0].trend_growth == 0.31
    assert m9.calls[0].trend_matched is True
    assert len(m11.verdict_calls) == 1
    assert metrics.get("orchestrator_completed_total") == 1
    assert len(m13.records) >= 7
    assert runs.list_events("run_happy_1")[-1].event_type == "done"


def test_retry_then_success_and_step_timeout() -> None:
    # Transient transport failure on attempt 1, succeeds on retry 1.
    m9_retry = MockM9Client(raise_sequence=[ClientTransportError("M9 503"), None])
    orch, _, metrics, _, _, _, _, _, _ = _make_orchestrator(m9=m9_retry)
    snap_ok = asyncio.run(
        orch.start_validate(
            ValidateRequest(
                run_id="run_retry_ok",
                idea=_sample_idea(),
                profile=_sample_profile(),
                estimated_hours=80.0,
            )
        )
    )
    assert snap_ok.status == RunStatus.COMPLETED
    assert len(m9_retry.calls) == 2
    assert metrics.get("orchestrator_step_retries_total") == 1

    # Timeout on every attempt exceeding step timeout -> fails cleanly & records timeout metric.
    cfg, _ = _load_cfg()
    fast_steps = cfg.steps.model_copy(
        update={
            "scorers": cfg.steps.scorers.model_copy(update={"timeout_s": 0.05, "max_retries": 1})
        }
    )
    fast_cfg = cfg.model_copy(update={"steps": fast_steps})
    m9_slow = MockM9Client(delay_s=0.25)
    orch_to, _, metrics_to, _, _, _, _, _, _ = _make_orchestrator(
        m9=m9_slow, config_override=fast_cfg
    )
    snap_to = asyncio.run(
        orch_to.start_validate(
            ValidateRequest(
                run_id="run_timeout",
                idea=_sample_idea(),
                profile=_sample_profile(),
                estimated_hours=80.0,
            )
        )
    )
    assert snap_to.status == RunStatus.FAILED
    assert snap_to.current_step == ValidateStep.SCORERS
    assert snap_to.error is not None and "timed out" in snap_to.error.lower()
    assert metrics_to.get("orchestrator_step_timeouts_total") == 2

    # Explicit ClientTimeoutError also trips timeout handling.
    m9_exc = MockM9Client(raise_sequence=[make_timeout_error(), make_timeout_error()])
    orch_exc, _, metrics_exc, _, _, _, _, _, _ = _make_orchestrator(m9=m9_exc)
    snap_exc = asyncio.run(
        orch_exc.start_validate(
            ValidateRequest(
                run_id="run_client_to",
                idea=_sample_idea(),
                profile=_sample_profile(),
                estimated_hours=80.0,
            )
        )
    )
    assert snap_exc.status == RunStatus.FAILED
    assert metrics_exc.get("orchestrator_step_timeouts_total") == 2


def test_budget_below_at_and_above_cap_with_single_step_approval_and_decline() -> None:
    # Step costs: intake=0.005 (1 step, 200 tok), evidence=0.02 (2 steps, 800 tok),
    # scorers=0.08 (6 steps, 4000 tok) -> total $0.105, 5000 tokens.

    # 1. Below cap -> allow all steps without pausing.
    below = BudgetConfig(max_cost_usd=0.20, max_steps=40, max_tokens=40000, max_pages=30)
    o_below, _, m_below, _, _, _, _, _, _ = _make_orchestrator(budget_override=below)
    s_below = asyncio.run(
        o_below.start_validate(
            ValidateRequest(
                run_id="run_below",
                idea=_sample_idea(),
                profile=_sample_profile(),
                estimated_hours=80.0,
            )
        )
    )
    assert s_below.status == RunStatus.COMPLETED
    assert m_below.get("orchestrator_budget_pauses_total") == 0

    # 2. Boundary AT cap (exact equality max_cost_usd=0.105, max_steps=11) -> MUST allow!
    exact_at = BudgetConfig(max_cost_usd=0.105, max_steps=15, max_tokens=5000, max_pages=30)
    o_at, _, m_at, _, _, _, _, _, _ = _make_orchestrator(budget_override=exact_at)
    s_at = asyncio.run(
        o_at.start_validate(
            ValidateRequest(
                run_id="run_at",
                idea=_sample_idea(),
                profile=_sample_profile(),
                estimated_hours=80.0,
            )
        )
    )
    assert s_at.status == RunStatus.COMPLETED
    assert m_at.get("orchestrator_budget_pauses_total") == 0

    # 3. Above cap at evidence ($0.025 > $0.02) AND again at scorers ($0.105 > $0.02):
    # Approving evidence applies ONLY to evidence; scorers must STILL ask for approval!
    tight = BudgetConfig(max_cost_usd=0.02, max_steps=40, max_tokens=40000, max_pages=30)
    o_tight, _, m_tight, _, _, _, _, _, _ = _make_orchestrator(budget_override=tight)
    p1 = asyncio.run(
        o_tight.start_validate(
            ValidateRequest(
                run_id="run_over",
                idea=_sample_idea(),
                profile=_sample_profile(),
                estimated_hours=80.0,
            )
        )
    )
    assert p1.status == RunStatus.AWAITING_APPROVAL
    assert p1.pending_approval is not None
    assert p1.pending_approval.step == ValidateStep.EVIDENCE

    # Approve evidence step -> runs evidence, then pauses AGAIN at scorers!
    p2 = asyncio.run(
        o_tight.submit_approval("run_over", ApprovalDecisionRequest(approved=True))
    )
    assert p2.status == RunStatus.AWAITING_APPROVAL
    assert p2.pending_approval is not None
    assert p2.pending_approval.step == ValidateStep.SCORERS

    # Approve scorers -> completes run!
    done = asyncio.run(
        o_tight.submit_approval("run_over", ApprovalDecisionRequest(approved=True))
    )
    assert done.status == RunStatus.COMPLETED
    assert m_tight.get("orchestrator_approvals_granted_total") == 2

    # 4. Decline pauses cleanly in DECLINED state.
    p_decl = asyncio.run(
        o_tight.start_validate(
            ValidateRequest(
                run_id="run_decline",
                idea=_sample_idea(),
                profile=_sample_profile(),
                estimated_hours=80.0,
            )
        )
    )
    assert p_decl.status == RunStatus.AWAITING_APPROVAL
    declined = asyncio.run(
        o_tight.submit_approval(
            "run_decline", ApprovalDecisionRequest(approved=False, reason="Too expensive")
        )
    )
    assert declined.status == RunStatus.DECLINED
    assert m_tight.get("orchestrator_approvals_declined_total") == 1


def test_single_abstain_never_calls_m11_and_reports_evidence_gate() -> None:
    m9 = MockM9Client(abstain_dimensions=[DimensionName.DIFFERENTIATION])
    m11 = MockM11Client()
    # Provide only 2 sources on 1 platform so evidence gate fails visibly too.
    thin_evidence = [
        EvidenceItem(
            evidence_id="card_1#c0",
            card_id="card_1",
            quote="Manual workflow is slow.",
            source="hackernews",
            url="https://news.ycombinator.com/item?id=1",
            retrieved_at="2026-11-01T00:00:00Z",
        ),
        EvidenceItem(
            evidence_id="card_2#c0",
            card_id="card_2",
            quote="Export errors happen often.",
            source="hackernews",
            url="https://news.ycombinator.com/item?id=2",
            retrieved_at="2026-11-05T00:00:00Z",
        ),
    ]
    orch, _, metrics, _, _, _, _, _, _ = _make_orchestrator(
        m6=MockM6Client(evidence=thin_evidence), m9=m9, m11=m11
    )
    snap = asyncio.run(
        orch.start_validate(
            ValidateRequest(
                run_id="run_abstain_1",
                idea=_sample_idea(),
                profile=_sample_profile(),
                estimated_hours=80.0,
            )
        )
    )

    assert snap.status == RunStatus.INSUFFICIENT_EVIDENCE
    assert m11.verdict_calls == []  # Never calls M11 or invents missing scores
    assert snap.verdict is None
    assert snap.insufficient_evidence is not None
    assert snap.insufficient_evidence.verdict == "INSUFFICIENT_EVIDENCE"
    assert snap.insufficient_evidence.missing_dimensions == [DimensionName.DIFFERENTIATION]
    assert "differentiation" in snap.insufficient_evidence.abstain_reasons
    assert snap.insufficient_evidence.evidence_gate == {
        "decision": "fail",
        "n_sources": 2,
        "n_platforms": 1,
        "min_sources": 3,
        "min_platforms": 2,
    }
    assert len(snap.insufficient_evidence.partial_scores) == 5
    assert metrics.get("orchestrator_insufficient_evidence_total") == 1


def test_missing_estimated_hours_clarify_once_and_no_silent_default() -> None:
    orch, _, metrics, _, _, _, m11, _, _ = _make_orchestrator()

    # Path A: Missing estimated_hours -> asks 1 clarifying question, then answer completes run.
    paused = asyncio.run(
        orch.start_validate(
            ValidateRequest(
                run_id="run_clarify_ok",
                idea=_sample_idea(),
                profile=_sample_profile(),
                estimated_hours=None,
            )
        )
    )
    assert paused.status == RunStatus.AWAITING_ANSWER
    assert len(paused.pending_questions) == 1
    assert paused.pending_questions[0].field == "estimated_hours"
    assert metrics.get("orchestrator_clarifying_questions_total") == 1

    # Poisoned clarifying answer rejected by M12 input rail.
    m12_reject = MockM12Client(reject_input=True)
    o_rej, _, _, _, _, _, _, _, _ = _make_orchestrator(m12=m12_reject)
    asyncio.run(
        o_rej.start_validate(
            ValidateRequest(
                run_id="run_clarify_rej",
                idea=_sample_idea(),
                profile=_sample_profile(),
            )
        )
    )
    # Force M12 allow during intake so we pause, then flip reject_input for answer.
    m12_rej_ans = MockM12Client()
    o_ans, _, _, _, _, _, _, _, _ = _make_orchestrator(m12=m12_rej_ans)
    asyncio.run(
        o_ans.start_validate(
            ValidateRequest(
                run_id="run_clarify_bad_ans",
                idea=_sample_idea(),
                profile=_sample_profile(),
            )
        )
    )
    m12_rej_ans._reject_input = True
    with pytest.raises(InputRejectedError):
        asyncio.run(
            o_ans.submit_answer(
                "run_clarify_bad_ans", AnswerRequest(answers={"estimated_hours": "bad input"})
            )
        )

    resumed = asyncio.run(
        orch.submit_answer("run_clarify_ok", AnswerRequest(estimated_hours=75.0))
    )
    assert resumed.status == RunStatus.COMPLETED
    assert resumed.gate_inputs is not None
    assert resumed.gate_inputs.estimated_hours == 75.0
    assert resumed.gate_sources["estimated_hours"] == "clarifying_answer:estimated_hours"

    # Path B: Answered WITHOUT estimated_hours -> NEVER silent default -> INSUFFICIENT_EVIDENCE.
    orch2, _, _, _, _, _, m11_2, _, _ = _make_orchestrator()
    paused2 = asyncio.run(
        orch2.start_validate(
            ValidateRequest(
                run_id="run_still_missing",
                idea=_sample_idea(),
                profile=_sample_profile(),
                estimated_hours=None,
            )
        )
    )
    assert paused2.status == RunStatus.AWAITING_ANSWER
    ended = asyncio.run(
        orch2.submit_answer(
            "run_still_missing", AnswerRequest(answers={"notes": "Not sure yet"})
        )
    )
    assert ended.status == RunStatus.INSUFFICIENT_EVIDENCE
    assert ended.missing_fields == ["estimated_hours"]
    assert ended.insufficient_evidence is not None
    assert ended.insufficient_evidence.missing_fields == ["estimated_hours"]
    assert ended.gate_sources["estimated_hours"] == "missing (no silent default)"
    assert m11_2.verdict_calls == []


def test_risk_blocker_and_duplicate_product_grounding_rules() -> None:
    # 1. Low risk score WITHOUT concrete risk_blocker string + invented duplicate name NOT in M6:
    m9_low = MockM9Client(
        score_overrides={DimensionName.RISK: 1.0},
        risk_blocker_reason=None,
        duplicate_feature="HallucinatedToolNotInM6",
    )
    orch1, _, _, _, _, _, _, _, _ = _make_orchestrator(m9=m9_low)
    s1 = asyncio.run(
        orch1.start_validate(
            ValidateRequest(
                run_id="run_no_blocker",
                idea=_sample_idea(),
                profile=_sample_profile(),
                estimated_hours=80.0,
            )
        )
    )
    assert s1.status == RunStatus.COMPLETED
    assert s1.gate_inputs is not None
    assert s1.gate_inputs.risk_blocker is None
    assert s1.gate_inputs.duplicate_product is None
    assert "low risk score alone ignored" in s1.gate_sources["risk_blocker"]
    assert "not present in M6 evidence" in s1.gate_sources["duplicate_product"]

    # 2. Concrete M9 risk_blocker string + candidate duplicate matching M6 evidence card name:
    m9_blocked = MockM9Client(
        score_overrides={DimensionName.RISK: 1.0, DimensionName.DIFFERENTIATION: 2.0},
        risk_blocker_reason="Requires HIPAA BAA for patient records",
    )
    orch2, _, _, _, _, _, _, _, _ = _make_orchestrator(m9=m9_blocked)
    s2 = asyncio.run(
        orch2.start_validate(
            ValidateRequest(
                run_id="run_blocker_dup",
                # Matches M6 card_hn_01 ('ClinicExportPro') grounded in evidence.
                idea=_sample_idea(name="ClinicExportPro"),
                profile=_sample_profile(),
                estimated_hours=80.0,
            )
        )
    )
    assert s2.status == RunStatus.COMPLETED
    assert s2.gate_inputs is not None
    assert s2.gate_inputs.risk_blocker == "Requires HIPAA BAA for patient records"
    assert s2.gate_inputs.duplicate_product == "ClinicExportPro"
    assert "m6_evidence_card:card_hn_01" in s2.gate_sources["duplicate_product"]
    assert s2.verdict is not None
    assert s2.verdict.verdict == "NO-GO"


def test_m7_null_trend_preserved_as_none_never_zero() -> None:
    m7_unmatched = MockM7Client(
        response=TrendGrowthResponse(
            run_id="r",
            matched=False,
            trend_growth=None,
            reason="No matching niche in M7",
        )
    )
    m9 = MockM9Client()
    orch, _, _, _, _, _, _, _, _ = _make_orchestrator(m7=m7_unmatched, m9=m9)
    snap = asyncio.run(
        orch.start_validate(
            ValidateRequest(
                run_id="run_null_trend",
                idea=_sample_idea(),
                profile=_sample_profile(),
                estimated_hours=80.0,
            )
        )
    )
    assert snap.status == RunStatus.COMPLETED
    assert snap.trend_matched is False
    assert snap.trend_growth is None
    assert m9.calls[0].trend_growth is None
    assert m9.calls[0].trend_matched is False


def test_whatif_selective_rerun_versions_override_labels_and_challenge() -> None:
    m9 = MockM9Client(
        score_overrides={
            DimensionName.COMPETITION: 1.8,
            DimensionName.DIFFERENTIATION: 2.2,
            DimensionName.DEMAND_PAIN: 2.5,
        }
    )
    m6 = MockM6Client()
    m7 = MockM7Client()
    m11 = MockM11Client()
    orch, _, _, _, _, _, _, _, _ = _make_orchestrator(m6=m6, m7=m7, m9=m9, m11=m11)

    v1_snap = asyncio.run(
        orch.start_validate(
            ValidateRequest(
                run_id="run_u7_u8",
                idea=_sample_idea(),
                profile=_sample_profile(),
                estimated_hours=80.0,
            )
        )
    )
    assert v1_snap.version == 1
    assert len(m6.calls) == 1
    assert len(m7.calls) == 1
    assert len(m9.calls) == 1

    # Pure score override -> ZERO M6, M7, M9 calls; creates v2; keeps v1 readable; labels override!
    v2_snap = asyncio.run(
        orch.submit_whatif(
            "run_u7_u8",
            WhatIfRunRequest(score_overrides={DimensionName.COMPETITION: 4.5}),
        )
    )
    assert v2_snap.version == 2
    assert len(v2_snap.versions) == 2
    assert v2_snap.versions[0].version == 1  # Old v1 stays readable
    assert v2_snap.versions[1].version == 2
    assert v2_snap.versions[1].score_labels[DimensionName.COMPETITION] == "override"
    assert v2_snap.versions[1].score_labels[DimensionName.DEMAND_PAIN] == "measured"
    assert v2_snap.versions[1].score_overrides[DimensionName.COMPETITION] == 4.5
    assert ValidateStep.EVIDENCE in v2_snap.versions[1].skipped_steps
    assert ValidateStep.SCORERS in v2_snap.versions[1].skipped_steps
    assert len(m6.calls) == 1  # Unchanged
    assert len(m7.calls) == 1  # Unchanged
    assert len(m9.calls) == 1  # Zero M9 calls!

    # Profile hours change -> M9 runs again, while M6 and M7 still skipped -> creates v3!
    v3_snap = asyncio.run(
        orch.submit_whatif(
            "run_u7_u8",
            WhatIfRunRequest(profile=_sample_profile(hours_per_week=25.0)),
        )
    )
    assert v3_snap.version == 3
    assert len(v3_snap.versions) == 3
    assert ValidateStep.SCORERS in v3_snap.versions[2].rerun_steps
    assert ValidateStep.EVIDENCE in v3_snap.versions[2].skipped_steps
    assert len(m6.calls) == 1
    assert len(m7.calls) == 1
    assert len(m9.calls) == 2

    # U8 Challenge: 1 M12-accepted objection + 1 M12-rejected objection:
    v4_snap = asyncio.run(
        orch.submit_challenge(
            "run_u7_u8",
            ChallengeRunRequest(
                objections=[
                    # Matches card_hn_01#c0 quote verbatim.
                    SkepticObjectionInput(
                        dimension=DimensionName.DEMAND_PAIN,
                        claim="Manual export workflows fail on CSV formatting",
                        evidence_ids=["card_hn_01#c0"],
                    ),
                    # Hallucinated evidence ID -> rejected by M12 -> saved to history only.
                    SkepticObjectionInput(
                        dimension=DimensionName.COMPETITION,
                        claim="Secret competitor owns 90% share",
                        evidence_ids=["card_invented#c99"],
                    ),
                ]
            ),
        )
    )
    assert v4_snap.version == 4
    assert len(v4_snap.accepted_challenges) == 1
    assert v4_snap.accepted_challenges[0].dimension == DimensionName.DEMAND_PAIN
    assert len(v4_snap.rejected_challenges) == 1
    assert "invented" in v4_snap.rejected_challenges[0].reason.lower()
    assert m11.verdict_calls[-1].challenges == v4_snap.accepted_challenges
