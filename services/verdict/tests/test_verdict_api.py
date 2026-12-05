"""HTTP endpoint tests for M11 Verdict Engine FastAPI service."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from services.verdict.src.main import create_app
from shared.schemas import ALL_DIMENSIONS


def _sample_payload() -> dict[str, object]:
    scores = [
        {
            "dimension": dim.value,
            "score": 4.0,
            "confidence": 0.85,
            "evidence_ids": [f"card_{dim.value}#c0"],
            "features": {"n_sources": 4},
            "reason": f"Solid evidence for {dim.value}",
            "rubric_version": f"{dim.value}@v3",
            "model": "scorer-lora@v2",
        }
        for dim in ALL_DIMENSIONS
    ]
    return {
        "idea_id": "idea_5",
        "version": 1,
        "run_id": "run_90",
        "scores": scores,
        "profile": {
            "user_id": "u_12",
            "skills": ["python", "react"],
            "hours_per_week": 10,
            "weeks_available": 12,
            "team_size": 2,
            "compute": "laptop",
            "goal": "portfolio",
            "interests": ["education"],
        },
        "gate_inputs": {
            "n_sources": 5,
            "n_platforms": 3,
            "estimated_hours": 120,
            "risk_blocker": None,
            "duplicate_product": None,
        },
        "challenges": [],
    }


def test_health_and_ready_endpoints(tmp_path: Path) -> None:
    app = create_app()
    with TestClient(app) as client:
        health_resp = client.get("/health")
        assert health_resp.status_code == 200
        assert health_resp.json()["status"] == "ok"

        ready_resp = client.get("/ready")
        assert ready_resp.status_code == 200
        assert ready_resp.json()["status"] == "ready"
        assert ready_resp.json()["engine_version"] == "m11@v1"

    # Missing config file makes /ready return 503 while /health remains 200.
    unready_app = create_app(config_path=tmp_path / "missing.yaml")
    unready_client = TestClient(unready_app)
    assert unready_client.get("/health").status_code == 200
    assert unready_client.get("/ready").status_code == 503


def test_post_verdict_and_whatif_endpoints() -> None:
    app = create_app()
    with TestClient(app) as client:
        payload = _sample_payload()
        resp = client.post("/verdict", json=payload)
        assert resp.status_code == 200
        body = resp.json()
        assert body["verdict"] == "GO"
        assert body["score"] == 80.0
        assert body["sensitivity"]["runs"] == 14

        whatif_payload = {
            **payload,
            "score_overrides": {"competition": 2.0, "feasibility": 2.0},
        }
        w_resp = client.post("/whatif", json=whatif_payload)
        assert w_resp.status_code == 200
        w_body = w_resp.json()
        assert w_body["version"] == 2
        assert w_body["verdict"] == "PIVOT"
        assert len(w_body["what_would_make_go"]) >= 1


def test_post_verdict_rejects_invalid_schema_payload() -> None:
    app = create_app()
    with TestClient(app) as client:
        payload = _sample_payload()
        payload["scores"] = payload["scores"][:-1]  # type: ignore[index]
        resp = client.post("/verdict", json=payload)
        assert resp.status_code == 422
