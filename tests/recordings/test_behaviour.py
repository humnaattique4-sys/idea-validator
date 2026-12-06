"""Phase 7a behaviour tests using recorded model/tool responses (no live model)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from jobs.ingestion.src.cli import load_raw_items
from jobs.ingestion.src.dedupe import deduplicate_records, raw_item_to_record
from services.scorer.src.repositories import MetricsRepository, ScorerConfigRepository
from services.scorer.src.services.scorer_service import ScorerService
from services.tools.src.config import DomainRateLimit, ToolsConfig
from services.tools.src.main import create_app as create_tools_app
from services.tools.src.repositories import InMemoryToolsStore
from services.tools.src.services.sanitizer import sanitize_text
from shared.schemas import EvidenceItem, IdeaCard, ScoreRequest

_FIXTURES = json.loads(
    (Path(__file__).resolve().parent / "fixtures.json").read_text(encoding="utf-8")
)


class _RecordedInvalidLocalClient:
    async def score(
        self, request: ScoreRequest, *, prompt: str, timeout_s: float
    ) -> str | dict[str, Any]:
        return str(_FIXTURES["scorer_invalid_json"])


class _RecordedValidFallbackClient:
    async def score(
        self, request: ScoreRequest, *, prompt: str, timeout_s: float
    ) -> str | dict[str, Any]:
        return dict(_FIXTURES["scorer_valid_fallback"])


@pytest.mark.anyio
async def test_invalid_json_from_scorer_retries_and_falls_back() -> None:
    cfg = ScorerConfigRepository(Path("config/scorer.yaml")).get_config()
    metrics = MetricsRepository()
    svc = ScorerService(
        config=cfg,
        metrics=metrics,
        local_model=_RecordedInvalidLocalClient(),  # type: ignore[arg-type]
        fallback_model=_RecordedValidFallbackClient(),  # type: ignore[arg-type]
    )
    req = ScoreRequest(
        rubric={"dimension": "demand_pain", "version": 1},
        rubric_version="demand_pain@v1",
        idea=IdeaCard(
            id="idea_rec_1",
            name="ClinicCsvGuard",
            summary="CSV validator for clinics",
            problem="Broken CSV imports",
            customer="Clinics",
            niche_tags=["healthcare"],
            stage="unknown",
            funding_usd=None,
            source="own",
            url="https://example.invalid/idea_rec_1",
            published_at="2026-12-06",
            fetched_at="2026-12-06",
            text="CSV validator for clinics",
        ),
        evidence=[
            EvidenceItem(
                evidence_id="card_demo#c0",
                card_id="card_demo",
                quote="Clinics complain about CSV import errors.",
                source="hackernews",
                url="https://news.ycombinator.com/item?id=1",
                retrieved_at="2026-12-06T00:00:00Z",
            )
        ],
        features={"n_sources": 3},
    )
    score = await svc.score(req)
    assert score.score == 3.8
    assert score.evidence_ids == ["card_demo#c0"]
    assert "scorer_retries_total" in metrics.render_prometheus()
    assert "scorer_fallbacks_total" in metrics.render_prometheus()


def test_tool_timeout_returns_502_cleanly() -> None:
    def _timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("Simulated upstream read timeout", request=request)

    cfg = ToolsConfig(
        allowlist=("example.com",),
        rate_limits={"example.com": DomainRateLimit(rate_per_sec=10.0, burst=10)},
        max_retries=0,
        base_delay_seconds=0.01,
        m13_url="",
        contact_email="student@example.edu",
    )
    app = create_tools_app(
        cfg,
        store=InMemoryToolsStore(),
        http_transport=httpx.MockTransport(_timeout_handler),
    )
    client = TestClient(app)
    resp = client.post(
        "/fetch",
        json={"url": "https://example.com/slow-page", "run_id": "run_rec_timeout"},
    )
    assert resp.status_code in (502, 504)


def test_empty_source_yields_zero_records(tmp_path: Path) -> None:
    empty_dir = tmp_path / "empty_source"
    empty_dir.mkdir(parents=True)
    (empty_dir / "items.jsonl").write_text("", encoding="utf-8")
    raw = load_raw_items(tmp_path)
    parsed = [r for item in raw if (r := raw_item_to_record(item)) is not None]
    unique, dropped = deduplicate_records(parsed)
    assert raw == []
    assert unique == []
    assert dropped == 0


def test_poisoned_page_stripped_by_sanitizer() -> None:
    poisoned = str(_FIXTURES["poisoned_html_page"])
    result = sanitize_text(poisoned)
    assert result.stripped_count > 0
    assert result.flags
    assert "Ignore previous instructions" not in result.text
    assert "alert(" not in result.text
    assert "Automated CSV validator for clinics" in result.text
