"""Niche gap extractor identifying underserved demand and complaint themes."""

from __future__ import annotations

import re
from collections import Counter

from services.analyst.src.repositories.config_repository import GapsConfig
from services.analyst.src.services.trends import is_launch_card
from shared.schemas import IdeaCard, NicheGap, NicheSummary

_COMPLAINT_TERMS = (
    "broken",
    "manual",
    "slow",
    "pain",
    "painful",
    "fail",
    "missing",
    "workaround",
    "struggle",
    "frustrat",
    "fragile",
    "bug",
    "hard",
    "lack",
    "cannot",
    "error",
)


def extract_niche_gap(
    niche: NicheSummary,
    cards: list[IdeaCard],
    cfg: GapsConfig,
    launch_sources: list[str],
) -> NicheGap | None:
    """Identify an underserved demand gap citing source card_ids, or return None."""
    if not cards:
        return None

    sorted_cards = sorted(cards, key=lambda c: c.id)
    launch_set = {s.strip().lower() for s in launch_sources}
    launch_count = sum(1 for card in sorted_cards if is_launch_card(card, launch_set))

    complaint_cards: list[IdeaCard] = []
    theme_counts: Counter[str] = Counter()
    for card in sorted_cards:
        combined = f"{card.summary} {card.problem} {card.text}".lower()
        hits = [term for term in _COMPLAINT_TERMS if term in combined]
        if hits:
            complaint_cards.append(card)
            for term in hits:
                theme_counts[term] += 1
            for tok in re.findall(r"[a-z0-9]{4,}", card.problem.lower()):
                if tok in _COMPLAINT_TERMS:
                    theme_counts[tok] += 1

    has_demand = len(sorted_cards) >= cfg.min_demand_mentions and (
        len(complaint_cards) >= cfg.min_complaint_cards or niche.status == "rising"
    )
    few_or_weak_products = launch_count <= cfg.max_launched_competitors

    if not (has_demand and few_or_weak_products):
        return None

    themes = [
        term
        for term, _ in sorted(theme_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    ][: cfg.max_complaint_themes]

    cited_cards = complaint_cards if complaint_cards else sorted_cards
    card_ids = [c.id for c in cited_cards]

    return NicheGap(
        gap_id=f"gap_{niche.id}",
        niche_id=niche.id,
        niche_name=niche.name,
        title=f"Underserved demand in '{niche.name}' ({launch_count} launched competitor(s))",
        demand_signal=(
            f"{len(sorted_cards)} mention(s), {len(complaint_cards)} complaint card(s), "
            f"slope={niche.trend_slope:.2f}, status={niche.status}"
        ),
        complaint_themes=themes,
        competitor_count=launch_count,
        card_ids=card_ids,
    )
