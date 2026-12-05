"""FastAPI endpoint tests for M7 Niche and Trend Analyst."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from services.analyst.src.clients import MockM6Client, MockM13Client, default_fixture_cards
from services.analyst.src.main import create_app
from services.analyst.src.routes.analyst import get_m6_client, get_m13_client


def test_health_ready_metrics_and_empty_get_before_analysis(tmp_path: Path) -> None:
    app = create_app()
    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok", "service": "analyst"}
        ready = client.get("/ready")
        assert ready.status_code == 200
        assert ready.json()["status"] == "ready"

        # Before any POST /analyze: GET /niches and GET /gaps return [] and null timestamp.
        niches = client.get("/niches")
        assert niches.status_code == 200
        assert niches.json() == {"last_analyzed_at": None, "niches": []}

        gaps = client.get("/gaps")
        assert gaps.status_code == 200
        assert gaps.json() == {"last_analyzed_at": None, "gaps": []}

        metrics = client.get("/metrics")
        assert metrics.status_code == 200
        assert "analyst_runs_total 0" in metrics.text

    bad_app = create_app(config_path=tmp_path / "missing.yaml")
    bad_client = TestClient(bad_app)
    assert bad_client.get("/health").status_code == 200
    assert bad_client.get("/ready").status_code == 503


def test_post_analyze_get_niches_gaps_and_trend_growth_http() -> None:
    app = create_app()
    m6 = MockM6Client()
    m13 = MockM13Client()
    app.dependency_overrides[get_m6_client] = lambda: m6
    app.dependency_overrides[get_m13_client] = lambda: m13

    cards = [card.model_dump(mode="json") for card in default_fixture_cards()]
    with TestClient(app) as client:
        analyze_resp = client.post(
            "/analyze",
            json={"run_id": "http_r1", "cards": cards},
        )
        assert analyze_resp.status_code == 200
        body = analyze_resp.json()
        assert body["card_count"] == len(cards)
        assert len(body["niches"]) >= 3
        assert len(body["niche_stats"]) >= 3
        assert len(body["gaps"]) >= 1

        # GET /niches and GET /gaps now carry populated entries + last_analyzed_at timestamp.
        niches_resp = client.get("/niches")
        assert niches_resp.status_code == 200
        assert niches_resp.json()["last_analyzed_at"] == body["analyzed_at"]
        assert len(niches_resp.json()["niches"]) == len(body["niches"])

        gaps_resp = client.get("/gaps")
        assert gaps_resp.status_code == 200
        assert gaps_resp.json()["last_analyzed_at"] == body["analyzed_at"]
        assert len(gaps_resp.json()["gaps"]) == len(body["gaps"])

        # POST /trend-growth matched and unmatched cases.
        tg_hit = client.post(
            "/trend-growth",
            json={
                "run_id": "http_tg1",
                "niche_tags": ["csv-export"],
                "text": "clinic manual csv export",
            },
        )
        assert tg_hit.status_code == 200
        assert tg_hit.json()["matched"] is True
        assert tg_hit.json()["trend_growth"] is not None

        tg_miss = client.post(
            "/trend-growth",
            json={
                "run_id": "http_tg2",
                "niche_tags": ["submarine-sonar"],
                "text": "deep ocean submarine hydrophone array",
            },
        )
        assert tg_miss.status_code == 200
        assert tg_miss.json()["matched"] is False
        assert tg_miss.json()["trend_growth"] is None

        metrics = client.get("/metrics")
        assert "analyst_runs_total 1" in metrics.text
        assert "analyst_trend_queries_total 2" in metrics.text
        assert len(m13.records) >= 4
