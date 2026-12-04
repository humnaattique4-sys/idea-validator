"""Monthly niche_stats builder, linear trend_slope calculator, and classifier."""

from __future__ import annotations

import re

from services.analyst.src.repositories.config_repository import ClassificationConfig
from shared.schemas import IdeaCard, NicheStat, NicheStatus

_MONTH_RE = re.compile(r"^(\d{4}-\d{2})")


def extract_month(card: IdeaCard) -> str:
    """Extract YYYY-MM from published_at (falling back to fetched_at)."""
    for candidate in (card.published_at, card.fetched_at):
        match = _MONTH_RE.match(candidate.strip())
        if match:
            return match.group(1)
    return "1970-01"


def is_launch_card(card: IdeaCard, launch_sources: set[str]) -> bool:
    """Return True when card represents a real product launch (stage != unknown or launch source)."""
    stage = card.stage.strip().lower()
    source = card.source.strip().lower()
    return (stage != "" and stage != "unknown") or source in launch_sources


def compute_niche_stats(
    niche_id: str,
    cards: list[IdeaCard],
    launch_sources: list[str],
) -> list[NicheStat]:
    """Aggregate monthly launches and mentions (mentions >= launches) per niche."""
    if not cards:
        return []
    launch_set = {s.strip().lower() for s in launch_sources}
    buckets: dict[str, list[IdeaCard]] = {}
    for card in cards:
        month = extract_month(card)
        buckets.setdefault(month, []).append(card)

    stats: list[NicheStat] = []
    for month in sorted(buckets.keys()):
        month_cards = buckets[month]
        launches = sum(1 for card in month_cards if is_launch_card(card, launch_set))
        mentions = len(month_cards)
        stats.append(
            NicheStat(
                niche_id=niche_id,
                month=month,
                launches=launches,
                mentions=mentions,
            )
        )
    return stats


def _month_index(ym: str) -> int:
    year, month = ym.split("-")
    return int(year) * 12 + (int(month) - 1)


def compute_trend_slope(stats: list[NicheStat]) -> float:
    """Compute OLS linear slope of monthly mentions across continuous calendar months."""
    if len(stats) < 2:
        return 0.0

    by_idx = {_month_index(s.month): float(s.mentions) for s in stats}
    min_idx = min(by_idx.keys())
    max_idx = max(by_idx.keys())
    if max_idx == min_idx:
        return 0.0

    xs = list(range(min_idx, max_idx + 1))
    ys = [by_idx.get(idx, 0.0) for idx in xs]
    n = len(xs)
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    numerator = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys, strict=True))
    denominator = sum((x - mean_x) ** 2 for x in xs)
    if denominator == 0.0:
        return 0.0
    return round(numerator / denominator, 4)


def classify_niche(
    size: int, trend_slope: float, cfg: ClassificationConfig
) -> NicheStatus:
    """Classify niche using documented precedence: rising -> saturated -> flat."""
    if size >= cfg.rising_min_size and trend_slope >= cfg.rising_min_slope:
        return "rising"
    if size >= cfg.saturated_min_size and trend_slope <= cfg.saturated_max_slope:
        return "saturated"
    return "flat"
