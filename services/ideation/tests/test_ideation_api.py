"""FastAPI endpoint tests for M8 Idea Generator agents."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from services.ideation.src.clients import (
    MockFallbackModelClient,
    MockIdeationModelClient,
    MockM6Client,
    MockM7Client,
    MockM12Client,
    MockM13Client,
)
from services.ideation.src.main import create_app
from services.ideation.src.routes.ideation import (
    get_fallback_model_client,
    get_m6_client,
    get_m7_client,
    get_m12_client,
    get_m13_client,
    get_primary_model_client,
)
from shared.schemas import BudgetConfig


def _sample_profile_payload() -> dict[str, object]:
    return {
        "user_id": "u_12",
        "skills": ["python", "fastapi"],
        "hours_per_week": 10,
        "weeks_available": 12,
        "team_size": 2,
        "compute": "laptop",
        "goal": "portfolio",
        "interests": ["devtools", "csv-export"],
    }


def test_health_ready_and_metrics_endpoints(tmp_path: Path) -> None:
    app = create_app()
    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok", "service": "ideation"}
        ready = client.get("/ready")
        assert ready.status_code == 200
        assert ready.json()["status"] == "ready"
        assert ready.json()["prompts_loaded"] == "3"

        metrics = client.get("/metrics")
        assert metrics.status_code == 200
        assert "ideation_runs_total 0" in metrics.text

    bad_app = create_app(ideation_config_path=tmp_path / "missing.yaml")
    bad_client = TestClient(bad_app)
    assert bad_client.get("/health").status_code == 200
    assert bad_client.get("/ready").status_code == 503


def test_post_generate_http_and_budget_stop_http() -> None:
    app = create_app()
    m13 = MockM13Client()
    app.dependency_overrides[get_m6_client] = lambda: MockM6Client()
    app.dependency_overrides[get_m7_client] = lambda: MockM7Client()
    app.dependency_overrides[get_m12_client] = lambda: MockM12Client()
    app.dependency_overrides[get_m13_client] = lambda: m13
    app.dependency_overrides[get_primary_model_client] = lambda: MockIdeationModelClient()
    app.dependency_overrides[get_fallback_model_client] = lambda: MockFallbackModelClient()

    with TestClient(app) as client:
        resp = client.post(
            "/generate",
            json={
                "run_id": "api_gen_1",
                "profile": _sample_profile_payload(),
                "niche": "csv-export",
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["run_id"] == "api_gen_1"
        assert len(body["surviving_ideas"]) == 1
        assert body["surviving_ideas"][0]["evidence_ids"]
        assert set(body["surviving_ideas"][0]["evidence_ids"]).issubset(
            {"card_csv_1", "card_csv_1#c0"}
        )
        assert body["stopped_reason"] == "converged"
        assert len(body["trace_ids"]) >= 4

        metrics = client.get("/metrics")
        assert "ideation_runs_total 1" in metrics.text

    # Budget cap too small even for round 1 -> returns HTTP 200 budget_approval_required.
    tight_m12 = MockM12Client(
        budget=BudgetConfig(max_cost_usd=0.01, max_steps=40, max_tokens=40000, max_pages=30)
    )
    app.dependency_overrides[get_m12_client] = lambda: tight_m12
    with TestClient(app) as client:
        resp_stop = client.post(
            "/generate",
            json={"run_id": "api_gen_stop", "profile": _sample_profile_payload()},
        )
        assert resp_stop.status_code == 200
        stop_body = resp_stop.json()
        assert stop_body["stopped_reason"] == "budget_approval_required"
        assert stop_body["approval_cost_usd"] == 0.02
        assert stop_body["rounds_used"] == 0
