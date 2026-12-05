"""Order-independent pure-Python TF-IDF card clustering behind CardClusterer Protocol."""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from shared.nlp.tfidf import (
    build_tfidf_vectors,
    compute_text_tag_similarity,
    cosine_similarity,
    tokenize_card,
    tokenize_query,
)
from shared.schemas import IdeaCard


@dataclass(frozen=True)
class ClusterGroup:
    """Named deterministic niche cluster of IdeaCards."""

    id: str
    name: str
    cards: list[IdeaCard]
    niche_tags: list[str]


@runtime_checkable
class CardClusterer(Protocol):
    """Swappable clustering interface for grouping IdeaCards into named niches."""

    def cluster(self, cards: list[IdeaCard]) -> list[ClusterGroup]:
        """Cluster cards into deterministic named niche groups."""
        ...


__all__ = [
    "CardClusterer",
    "ClusterGroup",
    "TfIdfCardClusterer",
    "compute_text_tag_similarity",
    "cosine_similarity",
    "tokenize_card",
    "tokenize_query",
]


class TfIdfCardClusterer:
    """Order-independent agglomerative TF-IDF cosine clusterer (pure Python)."""

    def __init__(
        self,
        *,
        similarity_threshold: float = 0.22,
        max_name_terms: int = 3,
        tag_weight: float = 2.0,
    ) -> None:
        self._threshold = similarity_threshold
        self._max_name_terms = max_name_terms
        self._tag_weight = max(1, int(round(tag_weight)))

    def cluster(self, cards: list[IdeaCard]) -> list[ClusterGroup]:
        if not cards:
            return []

        # Canonical sort guarantees 100% identical outputs regardless of card arrival order.
        ordered = sorted(cards, key=lambda c: (c.id, c.published_at, c.url))
        token_lists = [tokenize_card(card, tag_weight=self._tag_weight) for card in ordered]
        vectors, _ = build_tfidf_vectors(token_lists)

        n = len(ordered)
        pair_sim: dict[tuple[int, int], float] = {}
        for i in range(n):
            for j in range(i + 1, n):
                pair_sim[(i, j)] = cosine_similarity(vectors[i], vectors[j])

        # Average-linkage agglomerative clustering using canonical index order.
        clusters: list[list[int]] = [[i] for i in range(n)]
        while len(clusters) > 1:
            best_sim = -1.0
            best_pair: tuple[int, int] | None = None

            for idx_a in range(len(clusters)):
                for idx_b in range(idx_a + 1, len(clusters)):
                    grp_a = clusters[idx_a]
                    grp_b = clusters[idx_b]
                    total = 0.0
                    for i in grp_a:
                        for j in grp_b:
                            lo, hi = (i, j) if i < j else (j, i)
                            total += pair_sim[(lo, hi)]
                    avg_sim = total / (len(grp_a) * len(grp_b))
                    if avg_sim > best_sim + 1e-12:
                        best_sim = avg_sim
                        best_pair = (idx_a, idx_b)

            if best_pair is None or best_sim < self._threshold:
                break

            a_idx, b_idx = best_pair
            merged = sorted(clusters[a_idx] + clusters[b_idx])
            clusters[a_idx] = merged
            clusters.pop(b_idx)

        groups: list[ClusterGroup] = []
        for idx_list in clusters:
            grp_cards = [ordered[i] for i in idx_list]
            grp_vectors = [vectors[i] for i in idx_list]
            name, tags = self._derive_name_and_tags(grp_cards, grp_vectors)
            card_ids = [c.id for c in grp_cards]
            digest = hashlib.sha256(",".join(card_ids).encode("utf-8")).hexdigest()[:8]
            slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "cluster"
            niche_id = f"niche_{slug}_{digest}"
            groups.append(
                ClusterGroup(id=niche_id, name=name, cards=grp_cards, niche_tags=tags)
            )

        groups.sort(key=lambda g: g.id)
        return groups

    def _derive_name_and_tags(
        self, cards: list[IdeaCard], card_vectors: list[dict[str, float]]
    ) -> tuple[str, list[str]]:
        tag_counts: Counter[str] = Counter()
        for card in cards:
            for tag in card.niche_tags:
                clean = tag.strip().lower()
                if clean:
                    tag_counts[clean] += 1

        sorted_tags = [
            tag for tag, _ in sorted(tag_counts.items(), key=lambda kv: (-kv[1], kv[0]))
        ]

        term_weights: dict[str, float] = {}
        for vec in card_vectors:
            for term, weight in vec.items():
                term_weights[term] = term_weights.get(term, 0.0) + weight

        top_terms = [
            term
            for term, _ in sorted(term_weights.items(), key=lambda kv: (-kv[1], kv[0]))
        ][: self._max_name_terms]

        if sorted_tags and top_terms:
            primary_tag = sorted_tags[0]
            extra_terms = [t for t in top_terms if t not in primary_tag][:2]
            name_parts = [primary_tag, *extra_terms]
            name = " ".join(name_parts)
        elif sorted_tags:
            name = " ".join(sorted_tags[: self._max_name_terms])
        elif top_terms:
            name = " ".join(top_terms)
        else:
            name = cards[0].name.lower()

        return name, sorted_tags
