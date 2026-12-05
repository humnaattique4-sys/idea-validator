"""Unit tests for M11 Verdict Engine deterministic logic."""

from __future__ import annotations

from pathlib import Path

import pytest

from services.verdict.src.repositories import ConfigRepository, VerdictEngineConfig
from services.verdict.src.services import VerdictEngine
from shared.schemas import (
    ALL_DIMENSIONS,
    ChallengeObjection,
    DimensionName,
    DimensionScore,
    GateInputs,
    StudentProfile,
    VerdictConfigOverride,
    VerdictRequest,
    WhatIfRequest,
)


def _load_config() -> VerdictEngineConfig:
    repo = ConfigRepository(Path(__file__).resolve().parents[3] / "config" / "verdict.yaml")
    return repo.load()


def _make_profile(
    goal: str = "portfolio",
    hours_per_week: float = 10.0,
    weeks_available: float = 12.0,
    team_size: int = 2,
) -> StudentProfile:
    return StudentProfile.model_validate(
        {
            "user_id": "u_12",
            "skills": ["python", "react"],
            "hours_per_week": hours_per_week,
            "weeks_available": weeks_available,
            "team_size": team_size,
            "compute": "laptop",
            "goal": goal,
            "interests": ["devtools"],
        }
    )


def _make_scores(
    values: dict[DimensionName, float],
    confidences: dict[DimensionName, float] | None = None,
    missing_evidence: set[DimensionName] | None = None,
) -> list[DimensionScore]:
    missing = missing_evidence or set()
    confs = confidences or {}
    return [
        DimensionScore(
            dimension=dim,
            score=values[dim],
            confidence=confs.get(dim, 0.85),
            evidence_ids=[] if dim in missing else [f"card_{dim.value}#c0"],
            features={"n_sources": 4},
            reason=f"Evidence-backed score for {dim.value}",
            rubric_version=f"{dim.value}@v3",
            model="scorer-lora@v2",
        )
        for dim in ALL_DIMENSIONS
    ]


def _default_values() -> dict[DimensionName, float]:
    return {
        DimensionName.DEMAND_PAIN: 4.0,
        DimensionName.COMPETITION: 4.0,
        DimensionName.DIFFERENTIATION: 4.0,
        DimensionName.FEASIBILITY: 4.0,
        DimensionName.RISK: 4.0,
        DimensionName.LEARNING: 4.0,
    }


def _make_request(
    values: dict[DimensionName, float] | None = None,
    confidences: dict[DimensionName, float] | None = None,
    missing_evidence: set[DimensionName] | None = None,
    profile: StudentProfile | None = None,
    gate_inputs: GateInputs | None = None,
    challenges: list[ChallengeObjection] | None = None,
    config: VerdictConfigOverride | None = None,
) -> VerdictRequest:
    return VerdictRequest(
        idea_id="idea_test",
        version=1,
        run_id="run_test",
        scores=_make_scores(values or _default_values(), confidences, missing_evidence),
        profile=profile or _make_profile(),
        gate_inputs=gate_inputs
        or GateInputs(
            n_sources=5,
            n_platforms=3,
            estimated_hours=100.0,
            risk_blocker=None,
            duplicate_product=None,
        ),
        challenges=challenges or [],
        config=config,
    )


def test_determinism_identical_inputs_produce_identical_verdict() -> None:
    cfg = _load_config()
    engine = VerdictEngine()
    req = _make_request()
    v1 = engine.evaluate(req, cfg)
    v2 = engine.evaluate(req, cfg)
    assert v1.model_dump() == v2.model_dump()


def test_evidence_gate_source_and_platform_minimums() -> None:
    cfg = _load_config()
    engine = VerdictEngine()

    low_sources = engine.evaluate(
        _make_request(gate_inputs=GateInputs(n_sources=2, n_platforms=2, estimated_hours=50)),
        cfg,
    )
    assert low_sources.verdict == "INSUFFICIENT_EVIDENCE"
    assert low_sources.gates.evidence == "fail"
    assert "2 source(s)" in low_sources.gate_reasons["evidence"]

    low_platforms = engine.evaluate(
        _make_request(gate_inputs=GateInputs(n_sources=4, n_platforms=1, estimated_hours=50)),
        cfg,
    )
    assert low_platforms.verdict == "INSUFFICIENT_EVIDENCE"
    assert low_platforms.gates.evidence == "fail"
    assert "1 platform(s)" in low_platforms.gate_reasons["evidence"]


def test_evidence_gate_reports_which_dimensions_lacked_evidence_ids() -> None:
    cfg = _load_config()
    engine = VerdictEngine()
    res = engine.evaluate(
        _make_request(
            missing_evidence={DimensionName.COMPETITION, DimensionName.RISK},
        ),
        cfg,
    )
    assert res.verdict == "INSUFFICIENT_EVIDENCE"
    assert res.gates.evidence == "fail"
    reason = res.gate_reasons["evidence"]
    assert "competition" in reason
    assert "risk" in reason
    assert "demand_pain" not in reason


def test_feasibility_gate_team_hours_and_config_option() -> None:
    cfg = _load_config()
    engine = VerdictEngine()

    # 10 hours/week * 12 weeks * 2 people = 240h available -> 200h passes.
    req_pass = _make_request(
        profile=_make_profile(hours_per_week=10, weeks_available=12, team_size=2),
        gate_inputs=GateInputs(n_sources=4, n_platforms=2, estimated_hours=200.0),
    )
    res_pass = engine.evaluate(req_pass, cfg)
    assert res_pass.gates.feasibility == "pass"
    assert res_pass.verdict == "GO"

    # Toggle config option: hours_per_week_is_per_person=False -> 120h -> fails (80h gap).
    req_fail = _make_request(
        profile=_make_profile(hours_per_week=10, weeks_available=12, team_size=2),
        gate_inputs=GateInputs(n_sources=4, n_platforms=2, estimated_hours=200.0),
        config=VerdictConfigOverride(hours_per_week_is_per_person=False),
    )
    res_fail = engine.evaluate(req_fail, cfg)
    assert res_fail.gates.feasibility == "fail"
    assert res_fail.verdict == "NO-GO"
    assert "80.0h" in res_fail.gate_reasons["feasibility"]


def test_risk_and_duplicate_gates() -> None:
    cfg = _load_config()
    engine = VerdictEngine()

    risk_fail = engine.evaluate(
        _make_request(
            gate_inputs=GateInputs(
                n_sources=4,
                n_platforms=2,
                estimated_hours=50,
                risk_blocker="Scraping private medical records violates HIPAA",
            )
        ),
        cfg,
    )
    assert risk_fail.gates.risk == "fail"
    assert risk_fail.verdict == "NO-GO"
    assert "HIPAA" in risk_fail.gate_reasons["risk"]

    vals = _default_values()
    vals[DimensionName.DIFFERENTIATION] = 2.9
    dup_fail = engine.evaluate(
        _make_request(
            values=vals,
            gate_inputs=GateInputs(
                n_sources=4,
                n_platforms=2,
                estimated_hours=50,
                duplicate_product="CompetitorX",
            ),
        ),
        cfg,
    )
    assert dup_fail.gates.duplicate == "fail"
    assert dup_fail.verdict == "NO-GO"
    assert "CompetitorX" in dup_fail.gate_reasons["duplicate"]

    vals[DimensionName.DIFFERENTIATION] = 3.0
    dup_pass = engine.evaluate(
        _make_request(
            values=vals,
            gate_inputs=GateInputs(
                n_sources=4,
                n_platforms=2,
                estimated_hours=50,
                duplicate_product="CompetitorX",
            ),
        ),
        cfg,
    )
    assert dup_pass.gates.duplicate == "pass"
    assert dup_pass.verdict == "GO"


def test_challenges_applied_before_gates_and_score_with_caps_and_floors() -> None:
    cfg = _load_config()
    engine = VerdictEngine()

    vals = _default_values()
    vals[DimensionName.DIFFERENTIATION] = 3.0
    vals[DimensionName.RISK] = 0.4

    # 3 accepted objections on risk: score cap -1.0 (floored at 0.0), conf -0.3 (0.2 -> 0.0 floor).
    # 1 accepted objection on differentiation: 3.0 -> 2.5 -> triggers duplicate gate failure!
    # 1 unaccepted + 1 unsupported objection on demand_pain: must be discarded.
    challenges = [
        ChallengeObjection(
            dimension=DimensionName.DIFFERENTIATION,
            claim="Same workflow as CompetitorX",
            evidence_ids=["card_dup#c0"],
            accepted=True,
        ),
        ChallengeObjection(
            dimension=DimensionName.RISK,
            claim="Concern 1",
            evidence_ids=["card_r1#c0"],
            accepted=True,
        ),
        ChallengeObjection(
            dimension=DimensionName.RISK,
            claim="Concern 2",
            evidence_ids=["card_r2#c0"],
            accepted=True,
        ),
        ChallengeObjection(
            dimension=DimensionName.RISK,
            claim="Concern 3",
            evidence_ids=["card_r3#c0"],
            accepted=True,
        ),
        ChallengeObjection(
            dimension=DimensionName.DEMAND_PAIN,
            claim="Rejected objection",
            evidence_ids=["card_d1#c0"],
            accepted=False,
        ),
        ChallengeObjection(
            dimension=DimensionName.DEMAND_PAIN,
            claim="Accepted flag but no evidence",
            evidence_ids=[],
            accepted=True,
        ),
    ]
    confs = {d: 0.9 for d in ALL_DIMENSIONS}
    confs[DimensionName.RISK] = 0.2

    res = engine.evaluate(
        _make_request(
            values=vals,
            confidences=confs,
            gate_inputs=GateInputs(
                n_sources=3,
                n_platforms=2,
                estimated_hours=50,
                duplicate_product="CompetitorX",
            ),
            challenges=challenges,
        ),
        cfg,
    )
    score_by_dim = {s.dimension: s for s in res.scores}
    # Differentiation dropped from 3.0 -> 2.5 BEFORE duplicate gate, causing duplicate gate to fail!
    assert score_by_dim[DimensionName.DIFFERENTIATION].score == 2.5
    assert res.gates.duplicate == "fail"
    assert res.verdict == "NO-GO"
    # Risk started at 0.4, max penalty 1.0 -> floored at 0.0; conf 0.2 - 3*0.1 -> floored at 0.0.
    assert score_by_dim[DimensionName.RISK].score == 0.0
    assert score_by_dim[DimensionName.RISK].confidence == 0.0
    # Unaccepted/unsupported objections discarded; source/platform counts untouched.
    assert score_by_dim[DimensionName.DEMAND_PAIN].score == 4.0
    assert res.gates.evidence == "pass"


def test_confidence_threshold_abstains_below_point_five() -> None:
    cfg = _load_config()
    engine = VerdictEngine()

    # mean_conf = 0.4, n_sources = 3 -> 0.7*0.4 + 0.3*(3/5) = 0.28 + 0.18 = 0.46 < 0.5
    low_confs = {d: 0.4 for d in ALL_DIMENSIONS}
    res = engine.evaluate(
        _make_request(
            confidences=low_confs,
            gate_inputs=GateInputs(n_sources=3, n_platforms=2, estimated_hours=50),
        ),
        cfg,
    )
    assert res.confidence == pytest.approx(0.46, abs=1e-4)
    assert res.verdict == "INSUFFICIENT_EVIDENCE"


def test_thresholds_and_floor_edges_including_learning_exemption() -> None:
    cfg = _load_config()
    engine = VerdictEngine()

    # Exact T_go = 70.0 (all 3.5 -> weighted sum 350 / 5 = 70.0) -> GO
    vals_70 = {d: 3.5 for d in ALL_DIMENSIONS}
    assert engine.evaluate(_make_request(values=vals_70), cfg).verdict == "GO"

    # Just below T_go -> PIVOT
    vals_pivot = dict(vals_70)
    vals_pivot[DimensionName.COMPETITION] = 3.4  # 70 - 15*0.1/5 = 69.7
    res_pivot = engine.evaluate(_make_request(values=vals_pivot), cfg)
    assert res_pivot.score == 69.7
    assert res_pivot.verdict == "PIVOT"
    assert res_pivot.weakest_dimension == DimensionName.COMPETITION

    # Exact T_no = 50.0 (all 2.5 -> 50.0) -> PIVOT; below 50.0 -> NO-GO
    vals_50 = {d: 2.5 for d in ALL_DIMENSIONS}
    assert engine.evaluate(_make_request(values=vals_50), cfg).verdict == "PIVOT"
    vals_below_50 = dict(vals_50)
    vals_below_50[DimensionName.RISK] = 2.4  # 49.8
    res_nogo = engine.evaluate(_make_request(values=vals_below_50), cfg)
    assert res_nogo.score == 49.8
    assert res_nogo.verdict == "NO-GO"

    # Floor breach on first 5 dimensions (1.4 < 1.5) forces PIVOT even when score >= 70.
    vals_floor_breach = {
        DimensionName.DEMAND_PAIN: 4.5,
        DimensionName.COMPETITION: 4.5,
        DimensionName.DIFFERENTIATION: 4.5,
        DimensionName.FEASIBILITY: 4.5,
        DimensionName.RISK: 1.4,
        DimensionName.LEARNING: 4.5,
    }
    res_floor = engine.evaluate(_make_request(values=vals_floor_breach), cfg)
    assert res_floor.score >= 70.0
    assert res_floor.verdict == "PIVOT"
    assert res_floor.weakest_dimension == DimensionName.RISK

    # Learning dimension is exempt from the floor rule (Project.pdf Section 5.3).
    vals_learning_low = {
        DimensionName.DEMAND_PAIN: 4.8,
        DimensionName.COMPETITION: 4.8,
        DimensionName.DIFFERENTIATION: 4.8,
        DimensionName.FEASIBILITY: 4.8,
        DimensionName.RISK: 4.8,
        DimensionName.LEARNING: 0.5,
    }
    res_learn = engine.evaluate(_make_request(values=vals_learning_low), cfg)
    assert res_learn.score >= 70.0
    assert res_learn.verdict == "GO"


def test_section_5_4_worked_example_with_explicit_override() -> None:
    """Verify exact Project.pdf Section 5.4 arithmetic and explicit override (competition=3.0)."""
    cfg = _load_config()
    engine = VerdictEngine()

    worked_scores = {
        DimensionName.DEMAND_PAIN: 3.5,
        DimensionName.COMPETITION: 2.0,
        DimensionName.DIFFERENTIATION: 3.0,
        DimensionName.FEASIBILITY: 4.0,
        DimensionName.RISK: 3.5,
        DimensionName.LEARNING: 4.5,
    }
    # Make competition least confident (0.6) so +/-1 perturbation tests 73.5 - 3.0 = 70.5 >= 70.
    worked_confs = {d: 0.85 for d in ALL_DIMENSIONS}
    worked_confs[DimensionName.COMPETITION] = 0.6

    base = engine.evaluate(
        _make_request(
            values=worked_scores,
            confidences=worked_confs,
            profile=_make_profile(goal="portfolio"),
        ),
        cfg,
    )
    assert base.score == 70.5
    assert base.verdict == "GO"
    assert base.stability == "BORDERLINE"
    assert base.sensitivity.runs == 14
    assert any("weight:feasibility:-20%->PIVOT" in c for c in base.sensitivity.flipped_cases)

    # Verify exact feasibility -20% perturbed score (~69.9)
    perturbed_w = engine._perturb_weights(
        cfg.weights["portfolio"], DimensionName.FEASIBILITY, -0.20
    )
    perturbed_score = sum(perturbed_w[d] * worked_scores[d] for d in ALL_DIMENSIONS) / 5.0
    assert perturbed_score == pytest.approx(69.8667, abs=0.05)

    # Explicit override: raise competition from 2.0 to 3.0 -> 73.5, ~73.1 under feasibility w=20.
    whatif_req = WhatIfRequest(
        idea_id="idea_5",
        version=1,
        run_id="run_90",
        scores=_make_scores(worked_scores, worked_confs),
        profile=_make_profile(goal="portfolio"),
        gate_inputs=GateInputs(n_sources=5, n_platforms=3, estimated_hours=100),
        score_overrides={DimensionName.COMPETITION: 3.0},
    )
    after = engine.evaluate_whatif(whatif_req, cfg)
    assert after.version == 2
    assert after.score == 73.5
    assert after.verdict == "GO"
    assert after.stability == "STABLE"

    after_scores = dict(worked_scores)
    after_scores[DimensionName.COMPETITION] = 3.0
    after_perturbed = sum(perturbed_w[d] * after_scores[d] for d in ALL_DIMENSIONS) / 5.0
    assert after_perturbed == pytest.approx(73.0667, abs=0.05)


def test_whatif_minimal_search_finds_genuinely_smallest_change() -> None:
    """Verify minimal search finds the strictly smallest delta that flips PIVOT -> GO."""
    cfg = _load_config()
    engine = VerdictEngine()

    # Portfolio weights: feasibility=25, others 15/15/15/10/20.
    # Base score = (15*3.5 + 15*2.0 + 15*3.5 + 25*4.0 + 10*3.5 + 20*3.5)/5
    #            = (52.5 + 30 + 52.5 + 100 + 35 + 70)/5 = 340/5 = 68.0 (PIVOT).
    # To reach 70.0 (+2.0 weighted score = +10.0 weighted sum):
    # - feasibility (w=25) needs +0.4 -> 4.4 (smallest single-dim delta!)
    # - learning (w=20) needs +0.5 -> 4.0
    # - demand/comp/diff (w=15) need +0.7 -> +2.1
    pivot_scores = {
        DimensionName.DEMAND_PAIN: 3.5,
        DimensionName.COMPETITION: 2.0,
        DimensionName.DIFFERENTIATION: 3.5,
        DimensionName.FEASIBILITY: 4.0,
        DimensionName.RISK: 3.5,
        DimensionName.LEARNING: 3.5,
    }
    req = _make_request(values=pivot_scores, profile=_make_profile(goal="portfolio"))
    base = engine.evaluate(req, cfg)
    assert base.verdict == "PIVOT"
    assert base.score == 68.0
    assert len(base.what_would_make_go) >= 1

    best = base.what_would_make_go[0]
    assert best.dimension == DimensionName.FEASIBILITY
    assert best.delta == 0.4
    assert best.new_verdict == "GO"

    # Prove genuine minimality: no single-dimension delta < 0.4 on ANY dimension flips to GO.
    step = cfg.whatif.score_step
    for dim in ALL_DIMENSIONS:
        orig = pivot_scores[dim]
        k = 1
        while round(k * step, 4) < best.delta and round(orig + k * step, 4) <= 5.0:
            smaller_vals = dict(pivot_scores)
            smaller_vals[dim] = round(orig + k * step, 4)
            smaller_res = engine.evaluate(
                _make_request(values=smaller_vals, profile=_make_profile(goal="portfolio")),
                cfg,
            )
            assert smaller_res.verdict != "GO"
            k += 1

    # Applying best change via evaluate_whatif produces version 2 with GO verdict.
    applied = engine.evaluate_whatif(
        WhatIfRequest.model_validate({**req.model_dump(), "apply_best_change": True}),
        cfg,
    )
    assert applied.version == 2
    assert applied.verdict == "GO"
    assert applied.score == 70.0


def test_whatif_multi_dimension_fallback_when_single_dim_insufficient() -> None:
    cfg = _load_config()
    engine = VerdictEngine()

    low_scores = {
        DimensionName.DEMAND_PAIN: 2.0,
        DimensionName.COMPETITION: 2.0,
        DimensionName.DIFFERENTIATION: 2.0,
        DimensionName.FEASIBILITY: 2.0,
        DimensionName.RISK: 2.0,
        DimensionName.LEARNING: 2.0,
    }
    req = _make_request(values=low_scores, profile=_make_profile(goal="portfolio"))
    res = engine.evaluate(req, cfg)
    assert res.verdict == "NO-GO"
    assert res.score == 40.0
    assert len(res.what_would_make_go) == 1
    assert res.what_would_make_go[0].new_verdict == "GO"

    applied = engine.evaluate_whatif(
        WhatIfRequest.model_validate({**req.model_dump(), "apply_best_change": True}),
        cfg,
    )
    assert applied.verdict == "GO"
    assert applied.version == 2


def test_challenges_never_alter_sources_or_platforms_and_can_flip_confidence() -> None:
    cfg = _load_config()
    engine = VerdictEngine()

    # Base confidence = 0.7 * 0.50 + 0.3 * (3 / 5) = 0.35 + 0.18 = 0.53 (passes >= 0.5)
    confs = {d: 0.50 for d in ALL_DIMENSIONS}
    # 3 accepted objections on demand_pain drop its confidence by 0.3 -> 0.20
    # New mean_conf = (0.20 + 5*0.50)/6 = 0.45 -> 0.7*0.45 + 0.18 = 0.495 < 0.5!
    challenges = [
        ChallengeObjection(
            dimension=DimensionName.DEMAND_PAIN,
            claim=f"Objection {i}",
            evidence_ids=[f"card_c{i}#c0"],
            accepted=True,
        )
        for i in range(3)
    ]
    res = engine.evaluate(
        _make_request(
            confidences=confs,
            gate_inputs=GateInputs(n_sources=3, n_platforms=2, estimated_hours=50),
            challenges=challenges,
        ),
        cfg,
    )
    # Evidence gate still passes (n_sources=3, n_platforms=2 untouched by challenges),
    # while overall confidence drops below 0.5 -> INSUFFICIENT_EVIDENCE.
    assert res.gates.evidence == "pass"
    assert res.confidence == pytest.approx(0.495, abs=1e-4)
    assert res.verdict == "INSUFFICIENT_EVIDENCE"


def test_config_repository_loads_from_env_vars(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    custom_cfg = tmp_path / "verdict.yaml"
    repo_cfg = Path(__file__).resolve().parents[3] / "config" / "verdict.yaml"
    custom_cfg.write_text(
        repo_cfg.read_text(encoding="utf-8").replace('engine: "m11@v1"', 'engine: "m11@env"'),
        encoding="utf-8",
    )

    monkeypatch.setenv("VERDICT_CONFIG_PATH", str(custom_cfg))
    repo1 = ConfigRepository()
    assert repo1.load().versions.engine == "m11@env"

    monkeypatch.delenv("VERDICT_CONFIG_PATH")
    monkeypatch.setenv("CONFIG_DIR", str(tmp_path))
    repo2 = ConfigRepository()
    assert repo2.load().versions.engine == "m11@env"
