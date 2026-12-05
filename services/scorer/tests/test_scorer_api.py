"""FastAPI endpoint tests for M10 Scoring Model service."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from services.scorer.src.clients import MockHostedFallbackClient, MockLocalModelClient
from services.scorer.src.main import create_app
from services.scorer.src.routes.scorer import get_fallback_client, get_local_model_client


def _score_payload() -> dict[str, object]:
    return {
        "rubric": {"dimension": "demand_pain", "version": 1},
        "rubric_version": "demand_pain@v1",
        "idea": {
            "id": "idea_api_1",
            "name": "ClinicCsvGuard",
            "summary": "Pre-import CSV validator.",
            "problem": "CSV errors break billing imports.",
            "customer": "Clinics",
            "source": "hackernews",
            "url": "https://news.ycombinator.com/item?id=1",
            "published_at": "2026-10-01",
            "fetched_at": "2026-11-01",
            "text": "Validates CSV schemas cleanly.",
        },
        "evidence": [
            {
                "evidence_id": "card_hn#c0",
                "card_id": "card_hn",
                "quote": "Manual CSV exports fail.",
                "source": "hackernews",
                "url": "https://news.ycombinator.com/item?id=1",
                "retrieved_at": "2026-11-01T00:00:00Z",
            }
        ],
        "features": {"n_sources": 4},
    }


def test_health_ready_metrics_and_no_localhost(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[3]
    for cfg_name in ("scorer.yaml", "finetune.yaml"):
        lines = [
            ln
            for ln in (repo_root / "config" / cfg_name)
            .read_text(encoding="utf-8")
            .splitlines()
            if not ln.lstrip().startswith("#")
        ]
        assert all("localhost" not in ln.lower() and "127.0.0.1" not in ln for ln in lines)

    app = create_app()
    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok", "service": "scorer"}
        r = client.get("/ready")
        assert r.status_code == 200
        assert r.json()["status"] == "ready"
        assert "model_path" in r.json()

        m = client.get("/metrics")
        assert m.status_code == 200
        assert "scorer_requests_total 0" in m.text

    bad_app = create_app(config_path=tmp_path / "missing.yaml")
    bad_client = TestClient(bad_app)
    assert bad_client.get("/health").status_code == 200
    assert bad_client.get("/ready").status_code == 503


def test_post_score_http_and_fallback() -> None:
    app = create_app()
    app.dependency_overrides[get_local_model_client] = lambda: MockLocalModelClient()
    app.dependency_overrides[get_fallback_client] = lambda: MockHostedFallbackClient()

    with TestClient(app) as client:
        resp = client.post("/score", json=_score_payload())
        assert resp.status_code == 200
        body = resp.json()
        assert body["dimension"] == "demand_pain"
        assert body["rubric_version"] == "demand_pain@v1"
        assert body["evidence_ids"] == ["card_hn#c0"]
        assert body["model"] == "scorer-lora@v1"

    app.dependency_overrides[get_local_model_client] = lambda: MockLocalModelClient(
        responses=["bad-json-1", "bad-json-2"]
    )
    with TestClient(app) as client:
        fb_resp = client.post("/score", json=_score_payload())
        assert fb_resp.status_code == 200
        assert fb_resp.json()["model"] == "hosted-fallback@v1"
        assert "scorer_fallbacks_total 1" in client.get("/metrics").text
