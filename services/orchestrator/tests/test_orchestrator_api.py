"""FastAPI endpoint and SSE streaming tests for M3 Orchestrator."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from services.orchestrator.src.clients import (
    MockM6Client,
    MockM7Client,
    MockM9Client,
    MockM11Client,
    MockM12Client,
    MockM13Client,
)
from services.orchestrator.src.main import create_app
from services.orchestrator.src.routes.orchestrator import (
    get_m6_client,
    get_m7_client,
    get_m9_client,
    get_m11_client,
    get_m12_client,
    get_m13_client,
)
from shared.schemas import BudgetConfig


def _validate_payload(
    *,
    run_id: str | None = "api_run_1",
    estimated_hours: float | None = 80.0,
) -> dict[str, object]:
    payload: dict[str, object] = {
        "idea": {
            "id": "idea_api_1",
            "name": "SchemaCheckCLI",
            "summary": "FastAPI CSV validator for clinics.",
            "problem": "CSV exports fail billing imports.",
            "customer": "Clinic admins",
            "niche_tags": ["devtools", "healthcare"],
            "source": "user",
            "url": "https://example.org/ideas/schema-check",
            "published_at": "2026-11-01",
            "fetched_at": "2026-11-15",
            "text": "Validates CSV headers cleanly.",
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
    if run_id is not None:
        payload["run_id"] = run_id
    if estimated_hours is not None:
        payload["estimated_hours"] = estimated_hours
    return payload


def test_health_ready_metrics_and_no_localhost(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[3]
    orch_lines = [
        line
        for line in (repo_root / "config" / "orchestrator.yaml")
        .read_text(encoding="utf-8")
        .splitlines()
        if not line.lstrip().startswith("#")
    ]
    assert all("localhost" not in ln.lower() and "127.0.0.1" not in ln for ln in orch_lines)

    app = create_app()
    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok", "service": "orchestrator"}
        r = client.get("/ready")
        assert r.status_code == 200
        assert r.json()["status"] == "ready"
        assert "max_cost_usd" in r.json()

        m = client.get("/metrics")
        assert m.status_code == 200
        assert "orchestrator_runs_total 0" in m.text

    bad_app = create_app(orchestrator_config_path=tmp_path / "missing.yaml")
    bad_client = TestClient(bad_app)
    assert bad_client.get("/health").status_code == 200
    assert bad_client.get("/ready").status_code == 503


def test_full_validate_sse_events_get_run_whatif_challenge_and_discover_stub() -> None:
    app = create_app()
    m13 = MockM13Client()
    app.dependency_overrides[get_m6_client] = lambda: MockM6Client()
    app.dependency_overrides[get_m7_client] = lambda: MockM7Client()
    app.dependency_overrides[get_m9_client] = lambda: MockM9Client()
    app.dependency_overrides[get_m11_client] = lambda: MockM11Client()
    app.dependency_overrides[get_m12_client] = lambda: MockM12Client()
    app.dependency_overrides[get_m13_client] = lambda: m13

    with TestClient(app) as client:
        # Discover returns structured 501 not_implemented.
        disc = client.post(
            "/discover",
            json={"profile": _validate_payload()["profile"], "niche": "devtools"},
        )
        assert disc.status_code == 501
        assert disc.json()["status"] == "not_implemented"
        assert disc.json()["workflow"] == "discover"

        # Missing estimated_hours pauses in awaiting_answer, then POST /answer completes run.
        r1 = client.post(
            "/validate", json=_validate_payload(run_id="api_u5", estimated_hours=None)
        )
        assert r1.status_code == 200
        assert r1.json()["status"] == "awaiting_answer"

        r2 = client.post("/runs/api_u5/answer", json={"estimated_hours": 60.0})
        assert r2.status_code == 200
        assert r2.json()["status"] == "completed"
        assert r2.json()["version"] == 1

        # GET /runs/{id} returns full snapshot.
        got = client.get("/runs/api_u5")
        assert got.status_code == 200
        assert got.json()["run_id"] == "api_u5"

        # GET /runs/{id}/events returns SSE progress stream (agent, tool_call, spend, card, done).
        ev = client.get("/runs/api_u5/events")
        assert ev.status_code == 200
        assert "text/event-stream" in ev.headers["content-type"]
        assert "event: state" in ev.text
        assert "event: spend" in ev.text
        assert "event: done" in ev.text

        # U7 What-If creates v2.
        w = client.post(
            "/runs/api_u5/whatif",
            json={"score_overrides": {"competition": 4.8}},
        )
        assert w.status_code == 200
        assert w.json()["version"] == 2
        assert w.json()["versions"][1]["score_labels"]["competition"] == "override"

        # U8 Challenge creates v3 for accepted objection and records rejected reason.
        c = client.post(
            "/runs/api_u5/challenge",
            json={
                "objections": [
                    {
                        "dimension": "demand_pain",
                        "claim": "Manual export workflows fail on CSV formatting",
                        "evidence_ids": ["card_hn_01#c0"],
                    }
                ]
            },
        )
        assert c.status_code == 200
        assert c.json()["version"] == 3

        # Tight budget -> awaiting_approval -> approve -> completes.
        tight = MockM12Client(
            budget=BudgetConfig(max_cost_usd=0.01, max_steps=40, max_tokens=40000, max_pages=30)
        )
        app.dependency_overrides[get_m12_client] = lambda: tight
        r_pause = client.post(
            "/validate", json=_validate_payload(run_id="api_u4", estimated_hours=80.0)
        )
        assert r_pause.status_code == 200
        assert r_pause.json()["status"] == "awaiting_approval"

        r_decl = client.post(
            "/runs/api_u4/approve", json={"approved": False, "reason": "Stop run"}
        )
        assert r_decl.status_code == 200
        assert r_decl.json()["status"] == "declined"

        assert client.get("/runs/nonexistent").status_code == 404
