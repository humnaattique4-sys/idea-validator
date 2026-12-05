"""FastAPI endpoint tests for M9 Validation Agents."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from rubrics.loader import RubricLoader
from services.validators.src.clients import (
    MockHostedModelClient,
    MockM6Client,
    MockM10Client,
    MockM13Client,
)
from services.validators.src.main import create_app
from services.validators.src.repositories import ValidatorsConfigRepository
from services.validators.src.routes.validators import get_orchestrator
from services.validators.src.services import ValidationOrchestrator


def _sample_validate_payload() -> dict[str, object]:
    return {
        "run_id": "run_api_1",
        "idea": {
            "id": "card_8f21",
            "name": "ExampleApp",
            "summary": "One line on what it does with Python and FastAPI",
            "problem": "Manual exports are slow",
            "customer": "Solo founders",
            "niche_tags": ["devtools"],
            "stage": "launched",
            "funding_usd": 150000,
            "source": "hackernews",
            "url": "https://news.ycombinator.com/item?id=1",
            "published_at": "2026-03-02",
            "fetched_at": "2026-11-10",
            "text": "Automated CSV sync tool built in Python.",
        },
        "profile": {
            "user_id": "u_12",
            "skills": ["python", "fastapi"],
            "hours_per_week": 10,
            "weeks_available": 12,
            "team_size": 2,
            "compute": "laptop",
            "goal": "portfolio",
            "interests": ["devtools"],
        },
    }


def test_health_and_ready_endpoints(tmp_path: Path) -> None:
    app = create_app()
    with TestClient(app) as client:
        h = client.get("/health")
        assert h.status_code == 200
        assert h.json() == {"status": "ok", "service": "validators"}

        r = client.get("/ready")
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "ready"
        assert body["rubrics_loaded"] == "6"

    bad_app = create_app(config_path=tmp_path / "missing.yaml")
    bad_client = TestClient(bad_app)
    assert bad_client.get("/health").status_code == 200
    assert bad_client.get("/ready").status_code == 503


def test_post_validate_scores_returns_six_grounded_scores_and_abstains() -> None:
    repo = ValidatorsConfigRepository()
    cfg = repo.load()
    rubrics = ValidationOrchestrator.load_rubrics_for_config(
        cfg, RubricLoader(rubrics_dir=repo.rubrics_dir)
    )
    m6 = MockM6Client()
    m13 = MockM13Client()
    orch = ValidationOrchestrator(
        m6=m6,
        m10=MockM10Client(),
        hosted=MockHostedModelClient(),
        m13=m13,
        rubrics=rubrics,
        config=cfg,
    )

    app = create_app()
    app.dependency_overrides[get_orchestrator] = lambda: orch

    with TestClient(app) as client:
        resp = client.post("/validate-scores", json=_sample_validate_payload())
        assert resp.status_code == 200
        data = resp.json()
        assert data["run_id"] == "run_api_1"
        assert data["idea_id"] == "card_8f21"
        assert len(data["scores"]) == 6
        assert data["abstains"] == []
        assert all(len(s["evidence_ids"]) >= 1 for s in data["scores"])
        assert len(m13.records) == 16

    # Verify abstain flow over HTTP when a source is empty.
    m6_empty = MockM6Client(empty_for_queries={"legal privacy safety"})
    orch_abstain = ValidationOrchestrator(
        m6=m6_empty,
        m10=MockM10Client(),
        hosted=MockHostedModelClient(),
        m13=MockM13Client(),
        rubrics=rubrics,
        config=cfg,
    )
    app.dependency_overrides[get_orchestrator] = lambda: orch_abstain

    with TestClient(app) as client:
        resp = client.post("/validate-scores", json=_sample_validate_payload())
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["scores"]) == 5
        assert len(data["abstains"]) == 1
        assert data["abstains"][0]["dimension"] == "risk"


def test_post_validate_scores_rejects_invalid_payload() -> None:
    app = create_app()
    with TestClient(app) as client:
        payload = _sample_validate_payload()
        del payload["run_id"]
        resp = client.post("/validate-scores", json=payload)
        assert resp.status_code == 422
