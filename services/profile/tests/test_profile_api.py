"""Unit tests for M2 Profile, Session, and Cache service."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from libs.schemas import (
    DimensionName,
    DimensionScore,
    GateResults,
    SensitivitySummary,
    StudentProfile,
    ThresholdSnapshot,
    Verdict,
    VerdictVersions,
)
from services.profile.src.config import ProfileSettings
from services.profile.src.db import Base, build_engine
from services.profile.src.main import create_app
from services.profile.src.repositories import InMemoryCache
from services.profile.src.repositories.cache_repository import (
    retrieval_cache_key,
    verdict_cache_key,
)


def _make_client(tmp_path: Path, cache: InMemoryCache | None = None) -> TestClient:
    db_path = tmp_path / "test_profile.db"
    engine = build_engine(f"sqlite:///{db_path}")
    Base.metadata.create_all(engine)
    app = create_app(
        ProfileSettings(database_url=f"sqlite:///{db_path}"),
        engine=engine,
        cache=cache or InMemoryCache(),
    )
    return TestClient(app)


def _sample_verdict(idea_id: str = "idea_5", version: int = 1, score: float = 72.5) -> Verdict:
    scores = [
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
    return Verdict(
        idea_id=idea_id,
        version=version,
        run_id="run_90",
        verdict="GO" if score >= 70 else "PIVOT",
        stability="STABLE",
        score=score,
        confidence=0.82,
        gates=GateResults(evidence="pass", feasibility="pass", risk="pass", duplicate="pass"),
        weights={d.value: 15.0 for d in DimensionName},
        thresholds=ThresholdSnapshot(T_go=70.0, T_no=50.0, floor=1.5),
        scores=scores,
        weakest_dimension=DimensionName.COMPETITION,
        sensitivity=SensitivitySummary(runs=14, flipped=0),
        versions=VerdictVersions(engine="m11@v1", rubrics="r1", profile_weights="w1"),
    )


def test_health_ready_and_unready(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    assert client.get("/health").status_code == 200
    ready = client.get("/ready")
    assert ready.status_code == 200
    assert ready.json()["postgres"] == "ok"
    assert ready.json()["redis"] == "ok"

    class BrokenCache(InMemoryCache):
        def ping(self) -> bool:
            return False

    broken_client = _make_client(tmp_path, cache=BrokenCache())
    assert broken_client.get("/ready").status_code == 503


def test_profile_crud_and_versioning(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    assert client.get("/profile/u_12").status_code == 404

    profile = StudentProfile(
        user_id="u_12",
        skills=["python", "react"],
        hours_per_week=10,
        weeks_available=12,
        team_size=2,
        compute="laptop",
        goal="portfolio",
        interests=["education"],
    )
    r1 = client.put("/profile/u_12", json=profile.model_dump(mode="json"))
    assert r1.status_code == 200
    assert r1.json()["profile_version"] == 1

    updated = profile.model_copy(update={"hours_per_week": 20})
    r2 = client.put("/profile/u_12", json=updated.model_dump(mode="json"))
    assert r2.status_code == 200
    assert r2.json()["profile_version"] == 2

    fetched = client.get("/profile/u_12")
    assert fetched.status_code == 200
    assert fetched.json()["hours_per_week"] == 20
    assert fetched.json()["profile_version"] == 2


def test_runs_ideas_verdicts_compare_and_cache_keys(tmp_path: Path) -> None:
    cache = InMemoryCache()
    client = _make_client(tmp_path, cache=cache)

    # Runs CRUD
    run_res = client.post(
        "/runs",
        json={"run_id": "run_90", "user_id": "u_12", "kind": "validate", "idea_id": "idea_5"},
    )
    assert run_res.status_code == 201
    assert run_res.json()["status"] == "queued"

    patch_res = client.patch(
        "/runs/run_90",
        json={"status": "completed", "cost_usd": 0.012, "latency_ms": 420.0},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["status"] == "completed"
    assert client.get("/runs/run_90").json()["cost_usd"] == 0.012

    # Save two verdicts and compare
    v1 = _sample_verdict("idea_5", 1, 74.0)
    v2 = _sample_verdict("idea_6", 1, 61.0)
    save1 = client.post(
        "/verdicts",
        json={
            "verdict": v1.model_dump(mode="json"),
            "user_id": "u_12",
            "profile_version": 1,
            "rubric_version": "r1",
            "idea_title": "FastExport",
        },
    )
    assert save1.status_code == 201
    save2 = client.post(
        "/verdicts",
        json={
            "verdict": v2.model_dump(mode="json"),
            "user_id": "u_12",
            "profile_version": 1,
            "rubric_version": "r1",
            "idea_title": "SlowNote",
        },
    )
    assert save2.status_code == 201

    ideas = client.get("/ideas?user_id=u_12").json()["ideas"]
    assert len(ideas) == 2

    versions = client.get("/ideas/idea_5/versions").json()["versions"]
    assert len(versions) == 1
    assert versions[0]["verdict"] == "GO"

    comp = client.get("/compare?left=idea_5&right=idea_6")
    assert comp.status_code == 200
    assert comp.json()["left"]["verdict"] == "GO"
    assert comp.json()["right"]["verdict"] == "PIVOT"

    # Cache hit on matching profile_version + rubric_version
    hit = client.get("/verdicts/idea_5?version=1&profile_version=1&rubric_version=r1")
    assert hit.status_code == 200
    assert hit.json()["cache_hit"] is True

    # Cache miss when profile_version or rubric_version changes
    miss_pv = client.get("/verdicts/idea_5?version=1&profile_version=2&rubric_version=r1")
    assert miss_pv.status_code == 404
    miss_rv = client.get("/verdicts/idea_5?version=1&profile_version=1&rubric_version=r2")
    assert miss_rv.status_code == 404

    metrics_text = client.get("/metrics").text
    assert "profile_cache_hits_total 1" in metrics_text
    assert "profile_cache_misses_total 2" in metrics_text

    # Key format check
    assert verdict_cache_key("idea_5", 1, 2, "r3") == "verdict:idea_5:v1:pv2:rvr3"
    rk1 = retrieval_cache_key("export", {"source": ["hn"]}, 1, "r1")
    rk2 = retrieval_cache_key("export", {"source": ["hn"]}, 2, "r1")
    assert rk1 != rk2
    assert ":pv1:rvr1" in rk1
