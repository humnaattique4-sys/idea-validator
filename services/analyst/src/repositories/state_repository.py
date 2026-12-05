"""In-memory state repository storing the most recent M7 analysis snapshot."""

from __future__ import annotations

from dataclasses import dataclass
from threading import Lock

from shared.schemas import IdeaCard, NicheGap, NicheStat, NicheSummary


@dataclass(frozen=True)
class AnalysisSnapshot:
    """Immutable view of the latest analyzed niches, stats, gaps, and grouped cards."""

    last_analyzed_at: str | None
    niches: list[NicheSummary]
    niche_stats: list[NicheStat]
    gaps: list[NicheGap]
    cards_by_niche: dict[str, list[IdeaCard]]


class AnalystStateRepository:
    """Thread-safe store backing GET /niches, GET /gaps, and POST /trend-growth."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._snapshot = AnalysisSnapshot(
            last_analyzed_at=None,
            niches=[],
            niche_stats=[],
            gaps=[],
            cards_by_niche={},
        )

    def save(
        self,
        *,
        analyzed_at: str,
        niches: list[NicheSummary],
        niche_stats: list[NicheStat],
        gaps: list[NicheGap],
        cards_by_niche: dict[str, list[IdeaCard]],
    ) -> None:
        with self._lock:
            self._snapshot = AnalysisSnapshot(
                last_analyzed_at=analyzed_at,
                niches=list(niches),
                niche_stats=list(niche_stats),
                gaps=list(gaps),
                cards_by_niche={k: list(v) for k, v in cards_by_niche.items()},
            )

    def get_snapshot(self) -> AnalysisSnapshot:
        with self._lock:
            return self._snapshot
