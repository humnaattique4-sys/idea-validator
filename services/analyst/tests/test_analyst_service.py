"""Unit tests for M7 Niche and Trend Analyst clustering, trends, gaps, and tracing."""

from __future__ import annotations

import asyncio
import random
from pathlib import Path

from services.analyst.src.clients import MockM6Client, MockM13Client, default_fixture_cards
from services.analyst.src.repositories import (
    AnalystConfig,
    AnalystConfigRepository,
    AnalystStateRepository,
    MetricsRepository,
)
from services.analyst.src.repositories.config_repository import ClassificationConfig
from services.analyst.src.services import (
    AnalystService,
    classify_niche,
    compute_niche_stats,
    compute_trend_slope,
)
from shared.schemas import AnalyzeRequest, IdeaCard, TrendGrowthRequest


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def _load_config() -> AnalystConfig:
    return AnalystConfigRepository(_repo_root() / "config" / "analyst.yaml").load()


def _make_service(
    *,
    cards: list[IdeaCard] | None = None,
) -> tuple[AnalystService, AnalystStateRepository, MetricsRepository, MockM6Client, MockM13Client]:
    cfg = _load_config()
    state = AnalystStateRepository()
    metrics = MetricsRepository()
    m6 = MockM6Client(cards=cards)
    m13 = MockM13Client()
    svc = AnalystService(config=cfg, state=state, metrics=metrics, m6=m6, m13=m13)
    return svc, state, metrics, m6, m13


def test_deterministic_clustering_and_shuffle_invariance() -> None:
    cards = default_fixture_cards()
    shuffled = list(cards)
    random.Random(42).shuffle(shuffled)
    reversed_cards = list(reversed(cards))

    svc1, _, _, _, m13_1 = _make_service()
    svc2, _, _, _, _ = _make_service()
    svc3, _, _, _, _ = _make_service()

    res1 = asyncio.run(svc1.analyze(AnalyzeRequest(run_id="r1", cards=cards)))
    res2 = asyncio.run(svc2.analyze(AnalyzeRequest(run_id="r2", cards=shuffled)))
    res3 = asyncio.run(svc3.analyze(AnalyzeRequest(run_id="r3", cards=reversed_cards)))

    assert len(res1.niches) >= 3
    assert [(n.id, n.name, n.size, n.trend_slope, n.status, n.card_ids) for n in res1.niches] == [
        (n.id, n.name, n.size, n.trend_slope, n.status, n.card_ids) for n in res2.niches
    ]
    assert [(n.id, n.name, n.size, n.trend_slope, n.status, n.card_ids) for n in res1.niches] == [
        (n.id, n.name, n.size, n.trend_slope, n.status, n.card_ids) for n in res3.niches
    ]
    assert [(s.niche_id, s.month, s.launches, s.mentions) for s in res1.niche_stats] == [
        (s.niche_id, s.month, s.launches, s.mentions) for s in res2.niche_stats
    ]
    assert [(g.gap_id, g.niche_id, g.card_ids) for g in res1.gaps] == [
        (g.gap_id, g.niche_id, g.card_ids) for g in res2.gaps
    ]
    assert len(m13_1.records) >= 2


def test_empty_input_and_single_card_niche() -> None:
    svc, _, _, _, _ = _make_service()

    empty_res = asyncio.run(svc.analyze(AnalyzeRequest(run_id="r_empty", cards=[])))
    assert empty_res.card_count == 0
    assert empty_res.niches == []
    assert empty_res.niche_stats == []
    assert empty_res.gaps == []

    single = default_fixture_cards()[-1]
    single_res = asyncio.run(svc.analyze(AnalyzeRequest(run_id="r_single", cards=[single])))
    assert single_res.card_count == 1
    assert len(single_res.niches) == 1
    niche = single_res.niches[0]
    assert niche.size == 1
    assert niche.trend_slope == 0.0
    assert niche.status == "flat"
    assert niche.card_ids == [single.id]
    assert len(single_res.niche_stats) == 1
    assert single_res.niche_stats[0].mentions >= single_res.niche_stats[0].launches


def test_niche_stats_mentions_ge_launches_and_classification_thresholds() -> None:
    cfg = _load_config()
    cards = default_fixture_cards()
    svc, _, _, _, _ = _make_service()

    res = asyncio.run(svc.analyze(AnalyzeRequest(run_id="r_cls", cards=cards)))

    # Invariant: mentions >= launches for every (niche, month).
    for stat in res.niche_stats:
        assert stat.mentions >= stat.launches

    # Verify rising, saturated, and flat niches exist in fixture dataset.
    statuses = {n.status for n in res.niches}
    assert "rising" in statuses
    assert "saturated" in statuses
    assert "flat" in statuses

    # Verify rising / saturated / flat threshold boundaries directly.
    cls_cfg = cfg.classification
    assert classify_niche(cls_cfg.rising_min_size, cls_cfg.rising_min_slope, cls_cfg) == "rising"
    assert (
        classify_niche(cls_cfg.rising_min_size - 1, cls_cfg.rising_min_slope, cls_cfg) == "flat"
    )
    assert (
        classify_niche(cls_cfg.saturated_min_size, cls_cfg.saturated_max_slope, cls_cfg)
        == "saturated"
    )
    assert (
        classify_niche(cls_cfg.saturated_min_size - 1, cls_cfg.saturated_max_slope, cls_cfg)
        == "flat"
    )

    # Edge where BOTH rising and saturated could match: rising takes precedence over saturated.
    overlapping_cfg = ClassificationConfig(
        rising_min_size=2,
        rising_min_slope=0.25,
        saturated_min_size=5,
        saturated_max_slope=0.50,  # overlaps [0.25, 0.50] for size >= 5
    )
    assert classify_niche(size=6, trend_slope=0.35, cfg=overlapping_cfg) == "rising"
    assert classify_niche(size=6, trend_slope=0.10, cfg=overlapping_cfg) == "saturated"

    # Verify launch detection across stage != unknown and launch_sources.
    mixed = [
        IdeaCard(
            id="m1",
            name="A",
            summary="A",
            problem="P",
            customer="C",
            stage="unknown",
            source="producthunt",
            url="https://producthunt.com/posts/a",
            published_at="2026-09-01",
            fetched_at="2026-11-01",
            text="A",
        ),
        IdeaCard(
            id="m2",
            name="B",
            summary="B",
            problem="P",
            customer="C",
            stage="seed",
            source="hackernews",
            url="https://news.ycombinator.com/item?id=1",
            published_at="2026-09-10",
            fetched_at="2026-11-01",
            text="B",
        ),
        IdeaCard(
            id="m3",
            name="C",
            summary="C",
            problem="P",
            customer="C",
            stage="unknown",
            source="reddit",
            url="https://reddit.com/r/x/1",
            published_at="2026-09-15",
            fetched_at="2026-11-01",
            text="C",
        ),
    ]
    stats = compute_niche_stats("n1", mixed, ["producthunt"])
    assert len(stats) == 1
    assert stats[0].launches == 2
    assert stats[0].mentions == 3
    assert compute_trend_slope(stats) == 0.0


def test_gaps_always_cite_card_ids_and_use_m6_fallback_precedence() -> None:
    cards = default_fixture_cards()
    svc, _, _, m6, m13 = _make_service(cards=cards[:4])

    # When both cards and use_m6=True are given, provided cards take precedence (M6 not called).
    both_res = asyncio.run(
        svc.analyze(AnalyzeRequest(run_id="r_both", cards=cards, use_m6=True))
    )
    assert len(m6.calls) == 0
    assert both_res.card_count == len(cards)
    assert len(both_res.gaps) >= 1
    for gap in both_res.gaps:
        assert len(gap.card_ids) >= 1
        assert len(gap.complaint_themes) >= 1

    # When cards is None and use_m6=True, M6Client is called and traced as tool_call.
    m6_res = asyncio.run(svc.analyze(AnalyzeRequest(run_id="r_m6", cards=None, use_m6=True)))
    assert len(m6.calls) == 1
    assert m6_res.card_count == 4
    assert any(r.kind == "tool_call" and r.tool == "fetch_cards" for r in m13.records)


def test_trend_growth_returns_null_when_unmatched_and_value_when_matched() -> None:
    svc, _, _, _, m13 = _make_service()

    # Before analysis: unmatched -> trend_growth must be None, never 0.0.
    before = asyncio.run(
        svc.get_trend_growth(TrendGrowthRequest(run_id="t0", text="csv export clinic"))
    )
    assert before.matched is False
    assert before.trend_growth is None
    assert "No niches" in before.reason

    asyncio.run(svc.analyze(AnalyzeRequest(run_id="r_an", cards=default_fixture_cards())))

    matched = asyncio.run(
        svc.get_trend_growth(
            TrendGrowthRequest(
                run_id="t1",
                niche_tags=["csv-export", "healthcare-ops"],
                text="automated clinic invoice csv export",
            )
        )
    )
    assert matched.matched is True
    assert matched.trend_growth is not None
    assert matched.trend_growth > 0
    assert len(matched.card_ids) >= 1

    unmatched = asyncio.run(
        svc.get_trend_growth(
            TrendGrowthRequest(
                run_id="t2",
                niche_tags=["quantum-astronomy"],
                text="interstellar telescope mirror polishing",
            )
        )
    )
    assert unmatched.matched is False
    assert unmatched.trend_growth is None
    assert "similarity" in unmatched.reason.lower()
    assert any(r.agent == "trend_growth_lookup" for r in m13.records)
