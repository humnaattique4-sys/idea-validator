"""M7 Analyst orchestrating service with M6 fetch, clustering, stats, gaps, and M13 traces."""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime

from services.analyst.src.clients import M6Client, M13Client
from services.analyst.src.repositories import (
    AnalystConfig,
    AnalystStateRepository,
    MetricsRepository,
)
from services.analyst.src.services.clustering import (
    CardClusterer,
    TfIdfCardClusterer,
    compute_text_tag_similarity,
)
from services.analyst.src.services.gaps import extract_niche_gap
from services.analyst.src.services.trends import (
    classify_niche,
    compute_niche_stats,
    compute_trend_slope,
)
from shared.schemas import (
    AnalyzeRequest,
    AnalyzeResponse,
    GapsListResponse,
    IdeaCard,
    NicheGap,
    NichesListResponse,
    NicheStat,
    NicheSummary,
    TraceRecord,
    TrendGrowthRequest,
    TrendGrowthResponse,
)

logger = logging.getLogger(__name__)


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


class AnalystService:
    """Service layer for M7 Niche and Trend Analyst."""

    def __init__(
        self,
        *,
        config: AnalystConfig,
        state: AnalystStateRepository,
        metrics: MetricsRepository,
        m6: M6Client,
        m13: M13Client,
        clusterer: CardClusterer | None = None,
    ) -> None:
        self._config = config
        self._state = state
        self._metrics = metrics
        self._m6 = m6
        self._m13 = m13
        self._clusterer = clusterer or TfIdfCardClusterer(
            similarity_threshold=config.clustering.similarity_threshold,
            max_name_terms=config.clustering.max_name_terms,
            tag_weight=config.clustering.tag_weight,
        )

    async def analyze(self, request: AnalyzeRequest) -> AnalyzeResponse:
        """Cluster cards into niches, compute stats/slopes/classification/gaps, and trace."""
        step_id = 1
        cards: list[IdeaCard]

        # Per specification: if both cards and use_m6=True are given, use provided cards.
        if request.cards is not None:
            cards = list(request.cards)
            source_mode = "request_cards"
        else:
            source_mode = "m6_fetch"
            cards, step_id = await self._fetch_cards_from_m6(request, step_id)

        t0 = time.perf_counter()
        groups = self._clusterer.cluster(cards)
        cluster_latency = round((time.perf_counter() - t0) * 1000.0, 2)

        await self._emit_trace(
            TraceRecord(
                run_id=request.run_id,
                step_id=step_id,
                parent_step=None,
                agent="niche_analyst",
                kind="decision",
                input={"source": source_mode, "card_count": len(cards)},
                output={
                    "niche_count": len(groups),
                    "niche_ids": [g.id for g in groups],
                },
                latency_ms=cluster_latency,
                ts=_utc_now_iso(),
            )
        )
        step_id += 1

        niches: list[NicheSummary] = []
        all_stats: list[NicheStat] = []
        gaps: list[NicheGap] = []
        cards_by_niche: dict[str, list[IdeaCard]] = {}
        launch_sources = self._config.classification.launch_sources

        for group in groups:
            niche_stats = compute_niche_stats(group.id, group.cards, launch_sources)
            slope = compute_trend_slope(niche_stats)
            status = classify_niche(len(group.cards), slope, self._config.classification)
            niche = NicheSummary(
                id=group.id,
                name=group.name,
                size=len(group.cards),
                trend_slope=slope,
                status=status,
                niche_tags=group.niche_tags,
                card_ids=[c.id for c in group.cards],
            )
            niches.append(niche)
            all_stats.extend(niche_stats)
            cards_by_niche[niche.id] = list(group.cards)

            gap = extract_niche_gap(
                niche=niche,
                cards=group.cards,
                cfg=self._config.gaps,
                launch_sources=launch_sources,
            )
            if gap is not None:
                gaps.append(gap)

        all_stats.sort(key=lambda s: (s.niche_id, s.month))
        gaps.sort(key=lambda g: g.gap_id)

        analyzed_at = _utc_now_iso()
        self._state.save(
            analyzed_at=analyzed_at,
            niches=niches,
            niche_stats=all_stats,
            gaps=gaps,
            cards_by_niche=cards_by_niche,
        )

        self._metrics.inc("analyst_runs_total")
        self._metrics.inc("analyst_cards_clustered_total", len(cards))
        self._metrics.inc("analyst_niches_total", len(niches))
        self._metrics.inc("analyst_gaps_total", len(gaps))

        await self._emit_trace(
            TraceRecord(
                run_id=request.run_id,
                step_id=step_id,
                parent_step=step_id - 1,
                agent="trend_and_gap_analyst",
                kind="decision",
                input={"niches": len(niches)},
                output={
                    "stats_count": len(all_stats),
                    "gaps_count": len(gaps),
                    "gap_ids": [g.gap_id for g in gaps],
                },
                ts=_utc_now_iso(),
            )
        )

        return AnalyzeResponse(
            run_id=request.run_id,
            analyzed_at=analyzed_at,
            card_count=len(cards),
            niches=niches,
            niche_stats=all_stats,
            gaps=gaps,
        )

    def get_niches(self) -> NichesListResponse:
        """Return latest analyzed niches (empty list + null timestamp before first analysis)."""
        snap = self._state.get_snapshot()
        return NichesListResponse(last_analyzed_at=snap.last_analyzed_at, niches=snap.niches)

    def get_gaps(self) -> GapsListResponse:
        """Return latest analyzed gaps (empty list + null timestamp before first analysis)."""
        snap = self._state.get_snapshot()
        return GapsListResponse(last_analyzed_at=snap.last_analyzed_at, gaps=snap.gaps)

    async def get_trend_growth(self, request: TrendGrowthRequest) -> TrendGrowthResponse:
        """Lookup trend_growth for an idea/tags/niche_id; returns null when unmatched."""
        self._metrics.inc("analyst_trend_queries_total")
        snap = self._state.get_snapshot()

        if not snap.niches:
            resp = TrendGrowthResponse(
                run_id=request.run_id,
                matched=False,
                trend_growth=None,
                reason="No niches have been analyzed yet; run POST /analyze first.",
            )
            await self._emit_trend_trace(request, resp)
            return resp

        if request.niche_id:
            target = next((n for n in snap.niches if n.id == request.niche_id), None)
            if target is None:
                resp = TrendGrowthResponse(
                    run_id=request.run_id,
                    matched=False,
                    trend_growth=None,
                    reason=f"No analyzed niche matched niche_id '{request.niche_id}'.",
                )
            else:
                resp = TrendGrowthResponse(
                    run_id=request.run_id,
                    matched=True,
                    trend_growth=target.trend_slope,
                    niche_id=target.id,
                    niche_name=target.name,
                    status=target.status,
                    card_ids=target.card_ids,
                    reason=f"Matched niche '{target.id}' directly by niche_id.",
                )
            await self._emit_trend_trace(request, resp)
            return resp

        query_text = request.text
        query_tags = list(request.niche_tags)
        if request.idea is not None:
            idea = request.idea
            query_text = f"{idea.name} {idea.summary} {idea.problem} {idea.text} {query_text}"
            query_tags = list(dict.fromkeys([*idea.niche_tags, *query_tags]))

        best_sim = -1.0
        best_niche: NicheSummary | None = None
        tag_weight = int(round(self._config.clustering.tag_weight))
        for niche in snap.niches:
            sim = compute_text_tag_similarity(
                query_text=query_text,
                query_tags=query_tags,
                niche_cards=snap.cards_by_niche.get(niche.id, []),
                tag_weight=tag_weight,
            )
            if sim > best_sim:
                best_sim = sim
                best_niche = niche

        min_sim = self._config.trend_match.min_similarity
        if best_niche is None or best_sim < min_sim:
            resp = TrendGrowthResponse(
                run_id=request.run_id,
                matched=False,
                trend_growth=None,
                reason=(
                    f"No analyzed niche matched similarity >= {min_sim:.2f} "
                    f"(best similarity={max(0.0, best_sim):.3f})."
                ),
            )
        else:
            resp = TrendGrowthResponse(
                run_id=request.run_id,
                matched=True,
                trend_growth=best_niche.trend_slope,
                niche_id=best_niche.id,
                niche_name=best_niche.name,
                status=best_niche.status,
                card_ids=best_niche.card_ids,
                reason=(
                    f"Matched niche '{best_niche.name}' ({best_niche.id}) with "
                    f"similarity={best_sim:.3f}."
                ),
            )
        await self._emit_trend_trace(request, resp)
        return resp

    async def _fetch_cards_from_m6(
        self, request: AnalyzeRequest, start_step: int
    ) -> tuple[list[IdeaCard], int]:
        max_attempts = 1 + self._config.clients.m6.max_retries
        timeout_s = self._config.clients.m6.timeout_s
        last_exc: Exception | None = None

        for attempt in range(max_attempts):
            step_id = start_step + attempt
            t0 = time.perf_counter()
            try:
                cards = await self._m6.fetch_cards(
                    request.m6_query, request.m6_filters, timeout_s=timeout_s
                )
                latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                await self._emit_trace(
                    TraceRecord(
                        run_id=request.run_id,
                        step_id=step_id,
                        parent_step=None,
                        agent="niche_analyst",
                        kind="tool_call",
                        tool="fetch_cards",
                        input={"query": request.m6_query, "filters": request.m6_filters},
                        output={"card_count": len(cards)},
                        latency_ms=latency_ms,
                        retries=attempt,
                        ts=_utc_now_iso(),
                    )
                )
                return cards, step_id + 1
            except Exception as exc:
                last_exc = exc
                latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                await self._emit_trace(
                    TraceRecord(
                        run_id=request.run_id,
                        step_id=step_id,
                        parent_step=None,
                        agent="niche_analyst",
                        kind="tool_call",
                        tool="fetch_cards",
                        input={"query": request.m6_query, "filters": request.m6_filters},
                        output=None,
                        latency_ms=latency_ms,
                        retries=attempt,
                        error=f"{type(exc).__name__}: {exc}",
                        ts=_utc_now_iso(),
                    )
                )

        self._metrics.inc("analyst_m6_errors_total")
        assert last_exc is not None
        raise last_exc

    async def _emit_trend_trace(
        self, request: TrendGrowthRequest, response: TrendGrowthResponse
    ) -> None:
        await self._emit_trace(
            TraceRecord(
                run_id=request.run_id,
                step_id=1,
                parent_step=None,
                agent="trend_growth_lookup",
                kind="decision",
                input={
                    "niche_id": request.niche_id,
                    "niche_tags": request.niche_tags,
                    "has_idea": request.idea is not None,
                },
                output=response.model_dump(mode="json"),
                ts=_utc_now_iso(),
            )
        )

    async def _emit_trace(self, record: TraceRecord) -> None:
        try:
            await self._m13.trace(record, timeout_s=self._config.clients.m13.timeout_s)
        except Exception as exc:  # pragma: no cover
            logger.warning("Failed to emit M13 trace step %s: %s", record.step_id, exc)
