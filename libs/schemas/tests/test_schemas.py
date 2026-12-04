"""Unit tests for libs/schemas Pydantic models and JSON schema exports."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from libs.schemas import (
    ApproveRequest,
    ApproveResponse,
    CardsListResponse,
    DimensionName,
    DimensionScore,
    DiscoverRequest,
    DiscoverResponse,
    EvidenceItem,
    GateInputs,
    GateResults,
    IdeaCard,
    Profile,
    RunCreateRequest,
    RunEvent,
    RunRecord,
    RunTraceResponse,
    SearchRequest,
    SearchResponse,
    SensitivitySummary,
    StoredVerdictRecord,
    StudentProfile,
    ThresholdSnapshot,
    TraceCreateResponse,
    TraceRecord,
    ValidateRequest,
    ValidateResponse,
    Verdict,
    VerdictRequest,
    VerdictVersions,
    WhatIfSuggestion,
)
from libs.schemas.export import SCHEMA_MODELS, export_all


def _sample_profile() -> StudentProfile:
    return Profile(
        user_id="u_12",
        skills=["python", "react"],
        hours_per_week=10,
        weeks_available=12,
        team_size=2,
        compute="laptop",
        goal="portfolio",
        interests=["education"],
    )


def _sample_scores() -> list[DimensionScore]:
    return [
        DimensionScore(
            dimension=dim,
            score=3.5,
            confidence=0.8,
            evidence_ids=["card_8f21#c2"],
            features={"n_sources": 4},
            reason="Backed by card_8f21#c2",
            rubric_version=f"{dim.value}@v1",
            model="scorer-lora@v2",
        )
        for dim in DimensionName
    ]


def test_idea_card_and_url_validation() -> None:
    card = IdeaCard(
        id="card_8f21",
        name="ExampleApp",
        summary="One line on what it does",
        problem="Export is slow",
        customer="Students",
        niche_tags=["devtools"],
        stage="launched",
        funding_usd=1500000,
        source="hackernews",
        url="https://news.ycombinator.com/item?id=1",
        published_at="2026-03-02",
        fetched_at="2026-11-10",
        text="Cleaned text used for embeddings",
    )
    assert card.id == "card_8f21"

    with pytest.raises(ValidationError):
        IdeaCard(
            id="card_1",
            name="Bad",
            summary="Bad url",
            problem="p",
            customer="c",
            source="hn",
            url="ftp://example.com",
            published_at="2026-03-02",
            fetched_at="2026-11-10",
            text="text",
        )


def test_profile_alias_and_extra_forbid() -> None:
    p = _sample_profile()
    assert isinstance(p, StudentProfile)
    with pytest.raises(ValidationError):
        Profile(**{**p.model_dump(), "unknown_field": 1})


def test_verdict_and_request_validation() -> None:
    profile = _sample_profile()
    scores = _sample_scores()
    req = VerdictRequest(
        idea_id="idea_5",
        version=1,
        run_id="run_90",
        scores=scores,
        profile=profile,
        gate_inputs=GateInputs(n_sources=4, n_platforms=2, estimated_hours=100),
    )
    assert len(req.scores) == 6

    verdict = Verdict(
        idea_id="idea_5",
        version=2,
        run_id="run_90",
        verdict="GO",
        stability="STABLE",
        score=70.5,
        confidence=0.74,
        gates=GateResults(evidence="pass", feasibility="pass", risk="pass", duplicate="pass"),
        weights={d.value: 15.0 for d in DimensionName},
        thresholds=ThresholdSnapshot(T_go=70.0, T_no=50.0, floor=1.5),
        scores=scores,
        weakest_dimension=DimensionName.COMPETITION,
        what_would_make_go=[
            WhatIfSuggestion(change="Narrow segment", new_score=73.5, new_verdict="GO")
        ],
        sensitivity=SensitivitySummary(runs=14, flipped=0),
        versions=VerdictVersions(engine="m11@v1", rubrics="r5", profile_weights="w2"),
    )
    assert verdict.verdict == "GO"


def test_api_models_roundtrip() -> None:
    ev = EvidenceItem(
        evidence_id="card_8f21#c2",
        card_id="card_8f21",
        quote="Export is slow",
        source="hackernews",
        url="https://news.ycombinator.com/item?id=1",
        retrieved_at="2026-11-10T00:00:00Z",
    )
    sr = SearchRequest(query="slow export", top_k=5)
    sresp = SearchResponse(items=[ev], total=1, cache_hit=False, latency_ms=12.4)
    assert sresp.items[0].evidence_id == "card_8f21#c2"
    assert sr.top_k == 5

    card = IdeaCard(
        id="card_8f21",
        name="ExampleApp",
        summary="One line",
        problem="Export is slow",
        customer="Students",
        source="hackernews",
        url="https://news.ycombinator.com/item?id=1",
        published_at="2026-03-02",
        fetched_at="2026-11-10",
        text="Cleaned text",
    )
    cards_resp = CardsListResponse(cards=[card], total=1, limit=50, offset=0)
    assert cards_resp.cards[0].id == "card_8f21"

    tr = TraceRecord(
        run_id="run_90",
        step_id=12,
        parent_step=9,
        agent="competition_scorer",
        kind="tool_call",
        tool="search_kb",
        input={"query": "export"},
        output={"count": 1},
        tokens_in=812,
        tokens_out=140,
        cost_usd=0.0004,
        latency_ms=930.0,
        retries=0,
        model="scorer-lora@v2",
        cache_hit=False,
        error=None,
        ts="2026-11-10T00:00:00Z",
    )
    tcr = TraceCreateResponse(run_id="run_90", step_id=12)
    rtr = RunTraceResponse(run_id="run_90", records=[tr], total_cost_usd=0.0004)
    assert tcr.status == "recorded"
    assert rtr.records[0].step_id == 12

    rc = RunCreateRequest(run_id="run_90", user_id="u_12", kind="validate", idea_id="idea_5")
    rr = RunRecord(
        run_id="run_90",
        user_id="u_12",
        kind="validate",
        status="running",
        idea_id="idea_5",
        created_at="2026-11-10T00:00:00Z",
        updated_at="2026-11-10T00:00:01Z",
    )
    assert rc.kind == rr.kind

    profile = _sample_profile()
    dr = DiscoverRequest(user_id="u_12", profile=profile, niche="devtools")
    dresp = DiscoverResponse(run_id="run_90", status="queued")
    vr = ValidateRequest(
        user_id="u_12",
        profile=profile,
        idea_title="FastExport",
        idea_text="Export large tables in 1 click",
    )
    vresp = ValidateResponse(run_id="run_91", idea_id="idea_6", status="queued")
    assert dr.niche == "devtools"
    assert dresp.status == "queued"
    assert vr.idea_title == "FastExport"
    assert vresp.idea_id == "idea_6"

    evt = RunEvent(
        run_id="run_90",
        event="approval_required",
        seq=3,
        ts="2026-11-10T00:00:02Z",
        agent="orchestrator",
        data={"estimated_cost_usd": 0.65},
    )
    areq = ApproveRequest(approved=True, reason="Proceed")
    aresp = ApproveResponse(run_id="run_90", approved=True, status="running")
    assert evt.event == "approval_required"
    assert areq.approved and aresp.status == "running"

    svr = StoredVerdictRecord(
        verdict_id="v_1",
        idea_id="idea_5",
        version=1,
        run_id="run_90",
        profile_version=1,
        rubric_version="r1",
        verdict=Verdict(
            idea_id="idea_5",
            version=1,
            run_id="run_90",
            verdict="PIVOT",
            stability="BORDERLINE",
            score=62.0,
            confidence=0.8,
            gates=GateResults(evidence="pass", feasibility="pass", risk="pass", duplicate="pass"),
            weights={d.value: 15.0 for d in DimensionName},
            thresholds=ThresholdSnapshot(T_go=70.0, T_no=50.0, floor=1.5),
            scores=_sample_scores(),
            sensitivity=SensitivitySummary(runs=14, flipped=2),
            versions=VerdictVersions(engine="m11@v1", rubrics="r1", profile_weights="w1"),
        ),
        created_at="2026-11-10T00:00:03Z",
    )
    assert svr.verdict_id == "v_1"


def test_exported_json_schemas_are_valid_and_complete(tmp_path: Path) -> None:
    written = export_all(tmp_path)
    assert len(written) == len(SCHEMA_MODELS)
    for path in written:
        data = json.loads(path.read_text(encoding="utf-8"))
        assert "properties" in data or "$defs" in data

    repo_json_dir = Path(__file__).resolve().parents[1] / "json"
    for name in SCHEMA_MODELS:
        repo_file = repo_json_dir / f"{name}.schema.json"
        assert repo_file.exists(), f"Missing exported schema: {repo_file}"
