"""Tests verifying canonical shared schemas against Guide Section 2 examples."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from shared.schemas import (
    AbstainResult,
    AnalyzeRequest,
    AnswerRequest,
    ApprovalCheckRequest,
    BudgetConfig,
    ChallengeCheckRequest,
    ChallengeObjection,
    ChallengeRunRequest,
    ClaimCheckRequest,
    ClaimInput,
    DimensionScore,
    DiscoverStubResponse,
    EvidenceItem,
    GateInputs,
    GenerateRequest,
    IdeaCard,
    InputRailRequest,
    NicheGap,
    NicheStat,
    ProposedIdea,
    RunStatus,
    ScoreRequest,
    StudentProfile,
    TraceRecord,
    TrendGrowthRequest,
    TrendGrowthResponse,
    U8ChallengeRequest,
    ValidateRequest,
    ValidateScoresRequest,
    ValidateScoresResponse,
    ValidateStep,
    Verdict,
    VerdictRequest,
    WhatIfRequest,
    WhatIfRunRequest,
)
from shared.schemas.export import EXPORT_MODELS, export_json_schemas


def _sample_scores() -> list[dict[str, object]]:
    dims = [
        ("demand_pain", 3.5, 0.7),
        ("competition", 2.0, 0.8),
        ("differentiation", 3.0, 0.8),
        ("feasibility", 4.0, 0.9),
        ("risk", 3.5, 0.8),
        ("learning", 4.5, 0.9),
    ]
    return [
        {
            "dimension": dim,
            "score": score,
            "confidence": conf,
            "evidence_ids": ["card_8f21#c2", "card_77a1#c0"],
            "features": {"n_sources": 4, "trend_growth": 0.31},
            "reason": "Short explanation that cites the ids above",
            "rubric_version": f"{dim}@v3",
            "model": "scorer-lora@v2",
        }
        for dim, score, conf in dims
    ]


def test_idea_card_matches_guide_example() -> None:
    payload = {
        "id": "card_8f21",
        "name": "ExampleApp",
        "summary": "One line on what it does",
        "problem": "Manual exports take minutes",
        "customer": "Solo founders",
        "niche_tags": ["devtools"],
        "stage": "launched",
        "funding_usd": 1500000,
        "source": "hackernews",
        "url": "https://news.ycombinator.com/item?id=1",
        "published_at": "2026-03-02",
        "fetched_at": "2026-11-10",
        "text": "Cleaned text used for embeddings",
    }
    card = IdeaCard.model_validate(payload)
    assert card.id == "card_8f21"
    assert card.funding_usd == 1500000


def test_student_profile_matches_guide_example() -> None:
    payload = {
        "user_id": "u_12",
        "skills": ["python", "react"],
        "hours_per_week": 10,
        "weeks_available": 12,
        "team_size": 2,
        "compute": "laptop",
        "goal": "portfolio",
        "interests": ["education"],
    }
    profile = StudentProfile.model_validate(payload)
    assert profile.team_size == 2
    assert profile.goal == "portfolio"


def test_evidence_item_and_dimension_score_match_guide() -> None:
    evidence = EvidenceItem.model_validate(
        {
            "evidence_id": "card_8f21#c2",
            "card_id": "card_8f21",
            "quote": "Export is slow",
            "source": "hackernews",
            "url": "https://news.ycombinator.com/item?id=1",
            "retrieved_at": "2026-11-10T12:00:00Z",
        }
    )
    assert evidence.card_id == "card_8f21"

    dim_score = DimensionScore.model_validate(_sample_scores()[0])
    assert dim_score.dimension == "demand_pain"
    assert dim_score.score == 3.5


def test_verdict_and_trace_match_guide_examples() -> None:
    verdict = Verdict.model_validate(
        {
            "idea_id": "idea_5",
            "version": 2,
            "run_id": "run_90",
            "verdict": "GO",
            "stability": "BORDERLINE",
            "score": 70.5,
            "confidence": 0.74,
            "gates": {
                "evidence": "pass",
                "feasibility": "pass",
                "risk": "pass",
                "duplicate": "pass",
            },
            "weights": {
                "demand_pain": 15,
                "competition": 15,
                "differentiation": 15,
                "feasibility": 25,
                "risk": 10,
                "learning": 20,
            },
            "thresholds": {"T_go": 70, "T_no": 50, "floor": 1.5},
            "scores": _sample_scores(),
            "weakest_dimension": "competition",
            "what_would_make_go": [
                {
                    "change": "Narrow to X segment",
                    "new_score": 73.5,
                    "new_verdict": "GO",
                }
            ],
            "sensitivity": {"runs": 14, "flipped": 3},
            "versions": {"engine": "m11@v1", "rubrics": "r5", "profile_weights": "w2"},
        }
    )
    assert verdict.sensitivity.runs == 14

    trace = TraceRecord.model_validate(
        {
            "run_id": "run_90",
            "step_id": 12,
            "parent_step": 9,
            "agent": "competition_scorer",
            "kind": "tool_call",
            "tool": "search_kb",
            "input": "query",
            "output": "results",
            "tokens_in": 812,
            "tokens_out": 140,
            "cost_usd": 0.0004,
            "latency_ms": 930,
            "retries": 0,
            "model": "scorer-lora@v2",
            "cache_hit": False,
            "error": None,
            "ts": "2026-11-10T12:00:00Z",
        }
    )
    assert trace.step_id == 12


def test_verdict_request_validation_rejects_duplicate_or_missing_dimensions() -> None:
    scores = _sample_scores()
    scores[-1]["dimension"] = "demand_pain"
    with pytest.raises(ValidationError):
        VerdictRequest.model_validate(
            {
                "idea_id": "idea_1",
                "version": 1,
                "run_id": "run_1",
                "scores": scores,
                "profile": {
                    "user_id": "u_1",
                    "skills": ["python"],
                    "hours_per_week": 10,
                    "weeks_available": 10,
                    "team_size": 1,
                    "compute": "laptop",
                    "goal": "portfolio",
                    "interests": ["ai"],
                },
                "gate_inputs": {
                    "n_sources": 4,
                    "n_platforms": 2,
                    "estimated_hours": 50,
                    "risk_blocker": None,
                    "duplicate_product": None,
                },
            }
        )


def test_whatif_request_rejects_simultaneous_override_and_delta() -> None:
    with pytest.raises(ValidationError):
        WhatIfRequest.model_validate(
            {
                "idea_id": "idea_1",
                "version": 1,
                "run_id": "run_1",
                "scores": _sample_scores(),
                "profile": {
                    "user_id": "u_1",
                    "skills": ["python"],
                    "hours_per_week": 10,
                    "weeks_available": 10,
                    "team_size": 1,
                    "compute": "laptop",
                    "goal": "portfolio",
                    "interests": ["ai"],
                },
                "gate_inputs": GateInputs(
                    n_sources=4,
                    n_platforms=2,
                    estimated_hours=50,
                ).model_dump(),
                "challenges": [
                    ChallengeObjection(
                        dimension="competition",
                        claim="Direct clone exists",
                        evidence_ids=["card_1#c0"],
                        accepted=True,
                    ).model_dump()
                ],
                "score_overrides": {"competition": 3.0},
                "score_deltas": {"competition": 1.0},
            }
        )


def test_export_json_schemas_writes_valid_json(tmp_path: Path) -> None:
    files = export_json_schemas(tmp_path)
    assert len(files) == len(EXPORT_MODELS)
    for file_path in files:
        parsed = json.loads(file_path.read_text(encoding="utf-8"))
        assert "properties" in parsed


def test_trace_fallback_and_validator_schemas() -> None:
    trace = TraceRecord(
        run_id="run_1",
        step_id=1,
        agent="demand_pain_scorer",
        kind="llm_call",
        fallback=True,
        prompt_version="ideator@v1",
        ts="2026-12-04T00:00:00Z",
    )
    assert trace.fallback is True
    assert trace.prompt_version == "ideator@v1"

    req = ValidateScoresRequest.model_validate(
        {
            "idea": {
                "id": "card_8f21",
                "name": "ExampleApp",
                "summary": "One line",
                "problem": "Slow export",
                "customer": "Founders",
                "niche_tags": ["devtools"],
                "stage": "launched",
                "source": "hackernews",
                "url": "https://news.ycombinator.com/item?id=1",
                "published_at": "2026-03-02",
                "fetched_at": "2026-11-10",
                "text": "Export is slow",
            },
            "profile": {
                "user_id": "u_12",
                "skills": ["python"],
                "hours_per_week": 10,
                "weeks_available": 12,
                "team_size": 2,
                "compute": "laptop",
                "goal": "portfolio",
                "interests": ["devtools"],
            },
            "run_id": "run_1",
        }
    )
    assert req.run_id == "run_1"

    scores = [DimensionScore.model_validate(s) for s in _sample_scores()[:-1]]
    resp = ValidateScoresResponse(
        run_id="run_1",
        idea_id="card_8f21",
        scores=scores,
        abstains=[
            AbstainResult(
                dimension="learning",
                reason="Missing evidence",
                missing=["retrieved_evidence"],
            )
        ],
    )
    assert len(resp.scores) == 5
    assert len(resp.abstains) == 1

    # Score without evidence_ids cannot be emitted in ValidateScoresResponse.
    bad_score = scores[0].model_copy(update={"evidence_ids": []})
    with pytest.raises(ValidationError, match="must cite at least one evidence_id"):
        ValidateScoresResponse(
            run_id="run_1",
            idea_id="card_8f21",
            scores=[bad_score, *scores[1:]],
            abstains=[
                AbstainResult(
                    dimension="learning",
                    reason="Missing",
                    missing=["retrieved_evidence"],
                )
            ],
        )


def test_critic_schemas_roundtrip() -> None:
    claim_req = ClaimCheckRequest(
        run_id="run_c1",
        claims=[ClaimInput(claim="Export is slow", evidence_ids=["card_8f21#c2"])],
    )
    assert claim_req.claims[0].claim == "Export is slow"

    chal_req = ChallengeCheckRequest.model_validate(
        {
            "run_id": "run_c2",
            "objections": [
                {
                    "dimension": "competition",
                    "claim": "Existing competitor exists",
                    "evidence_ids": ["card_1#c0"],
                }
            ],
        }
    )
    assert len(chal_req.objections) == 1

    u8_req = U8ChallengeRequest(
        claim=ClaimInput(claim="Export is slow", evidence_ids=["card_8f21#c2"])
    )
    assert u8_req.run_id == "critic_u8"

    rail_req = InputRailRequest(text="")
    assert rail_req.text == ""

    budget_req = ApprovalCheckRequest(
        current_cost_usd=0.25,
        current_steps=10,
        current_tokens=5000,
        budget=BudgetConfig(max_cost_usd=1.0, max_steps=40, max_tokens=50000, max_pages=30),
    )
    assert budget_req.budget is not None
    assert budget_req.budget.max_cost_usd == 1.0


def test_analyst_schemas_and_constraints() -> None:
    stat = NicheStat(niche_id="niche_1", month="2026-10", launches=1, mentions=3)
    assert stat.mentions >= stat.launches

    with pytest.raises(ValidationError, match="mentions"):
        NicheStat(niche_id="niche_1", month="2026-10", launches=3, mentions=1)

    with pytest.raises(ValidationError):
        NicheGap(
            gap_id="gap_1",
            niche_id="niche_1",
            niche_name="Devtools",
            title="Gap",
            demand_signal="High",
            competitor_count=1,
            card_ids=[],
        )

    with pytest.raises(ValidationError):
        AnalyzeRequest(cards=None, use_m6=False)

    with pytest.raises(ValidationError):
        TrendGrowthRequest()

    unmatched = TrendGrowthResponse(
        run_id="r1", matched=False, trend_growth=None, reason="No niche matched"
    )
    assert unmatched.trend_growth is None


def test_orchestrator_schemas_and_conflicts() -> None:
    assert ValidateStep.INTAKE.value == "intake"
    assert RunStatus.AWAITING_APPROVAL.value == "awaiting_approval"

    val_req = ValidateRequest.model_validate(
        {
            "idea": {
                "id": "card_1",
                "name": "ClinicSync",
                "summary": "Sync tool",
                "problem": "CSV errors",
                "customer": "Clinics",
                "source": "hackernews",
                "url": "https://news.ycombinator.com/item?id=1",
                "published_at": "2026-10-01",
                "fetched_at": "2026-11-10",
                "text": "Sync tool text",
            },
            "profile": {
                "user_id": "u_12",
                "skills": ["python"],
                "hours_per_week": 10,
                "weeks_available": 12,
                "team_size": 1,
                "compute": "laptop",
                "goal": "portfolio",
                "interests": ["devtools"],
            },
        }
    )
    assert val_req.estimated_hours is None

    ans = AnswerRequest(estimated_hours=80.0, answers={"compute_confirm": "laptop"})
    assert ans.estimated_hours == 80.0

    chal = ChallengeRunRequest.model_validate(
        {
            "objections": [
                {
                    "dimension": "competition",
                    "claim": "Incumbent exists",
                    "evidence_ids": ["card_1#c0"],
                }
            ]
        }
    )
    assert len(chal.objections) == 1

    with pytest.raises(ValidationError, match="Cannot pass both score_overrides and score_deltas"):
        WhatIfRunRequest(
            score_overrides={"competition": 3.0},
            score_deltas={"competition": 0.5},
        )

    stub = DiscoverStubResponse(detail="Not implemented")
    assert stub.status == "not_implemented"


def test_ideation_schemas_require_citations() -> None:
    with pytest.raises(ValidationError):
        ProposedIdea(
            idea_id="i1",
            name="TestIdea",
            summary="Summary",
            problem="Problem",
            customer="Students",
            estimated_hours=40.0,
            evidence_ids=[],
        )

    gen_req = GenerateRequest(
        profile=StudentProfile.model_validate(
            {
                "user_id": "u_12",
                "skills": ["python"],
                "hours_per_week": 10,
                "weeks_available": 12,
                "team_size": 2,
                "compute": "laptop",
                "goal": "portfolio",
                "interests": ["devtools"],
            }
        ),
        niche="devtools",
    )
    assert gen_req.niche == "devtools"


def test_scorer_request_schema_requires_dimension() -> None:
    req = ScoreRequest.model_validate(
        {
            "rubric": {"dimension": "demand_pain", "version": 1},
            "idea": {
                "id": "card_1",
                "name": "ClinicSync",
                "summary": "Sync tool",
                "problem": "CSV errors",
                "customer": "Clinics",
                "source": "hackernews",
                "url": "https://news.ycombinator.com/item?id=1",
                "published_at": "2026-10-01",
                "fetched_at": "2026-11-10",
                "text": "Sync tool text",
            },
            "evidence": [],
        }
    )
    assert req.dimension.value == "demand_pain"
    assert req.resolved_rubric_version == "demand_pain@v1"
