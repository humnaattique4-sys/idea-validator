"""Order-independent pure-Python TF-IDF card clustering behind CardClusterer Protocol."""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from shared.schemas import IdeaCard

_STOPWORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "that",
        "this",
        "from",
        "are",
        "was",
        "were",
        "have",
        "has",
        "had",
        "not",
        "but",
        "all",
        "any",
        "can",
        "will",
        "into",
        "about",
        "more",
        "than",
        "very",
        "some",
        "only",
        "app",
        "tool",
        "users",
        "user",
        "every",
        "need",
        "using",
    }
)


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


def tokenize_card(card: IdeaCard, tag_weight: int = 2) -> list[str]:
    """Extract deterministic normalized tokens from card text and boosted niche_tags."""
    base_text = f"{card.name} {card.summary} {card.problem} {card.customer} {card.text}"
    words = [
        tok
        for tok in re.findall(r"[a-z0-9]{2,}", base_text.lower())
        if tok not in _STOPWORDS and not tok.isdigit()
    ]
    tag_tokens: list[str] = []
    for tag in sorted(card.niche_tags):
        parts = [
            tok
            for tok in re.findall(r"[a-z0-9]{2,}", tag.lower())
            if tok not in _STOPWORDS and not tok.isdigit()
        ]
        for _ in range(max(1, tag_weight)):
            tag_tokens.extend(parts)
    return words + tag_tokens


def tokenize_query(text: str, niche_tags: list[str], tag_weight: int = 2) -> list[str]:
    """Extract normalized tokens for matching an idea or query against niches."""
    words = [
        tok
        for tok in re.findall(r"[a-z0-9]{2,}", text.lower())
        if tok not in _STOPWORDS and not tok.isdigit()
    ]
    tag_tokens: list[str] = []
    for tag in sorted(niche_tags):
        parts = [
            tok
            for tok in re.findall(r"[a-z0-9]{2,}", tag.lower())
            if tok not in _STOPWORDS and not tok.isdigit()
        ]
        for _ in range(max(1, tag_weight)):
            tag_tokens.extend(parts)
    return words + tag_tokens


def _build_tfidf_vectors(
    token_lists: list[list[str]],
) -> tuple[list[dict[str, float]], dict[str, float]]:
    """Compute L2-normalized TF-IDF vectors and IDF weights deterministically."""
    n_docs = len(token_lists)
    if n_docs == 0:
        return [], {}

    df: Counter[str] = Counter()
    for tokens in token_lists:
        df.update(set(tokens))

    idf = {
        term: math.log((n_docs + 1.0) / (freq + 1.0)) + 1.0
        for term, freq in sorted(df.items())
    }

    vectors: list[dict[str, float]] = []
    for tokens in token_lists:
        tf: Counter[str] = Counter(tokens)
        total = max(1, len(tokens))
        vec = {term: (count / total) * idf[term] for term, count in tf.items()}
        norm = math.sqrt(sum(v * v for v in vec.values()))
        if norm > 0.0:
            vec = {term: val / norm for term, val in vec.items()}
        vectors.append(vec)
    return vectors, idf


def cosine_similarity(vec_a: dict[str, float], vec_b: dict[str, float]) -> float:
    """Compute cosine similarity between two sparse L2-normalized vectors."""
    if len(vec_a) > len(vec_b):
        vec_a, vec_b = vec_b, vec_a
    return sum(val * vec_b.get(term, 0.0) for term, val in vec_a.items())


def compute_text_tag_similarity(
    *,
    query_text: str,
    query_tags: list[str],
    niche_cards: list[IdeaCard],
    tag_weight: int = 2,
) -> float:
    """Compute deterministic similarity between a query/idea and a niche's cards."""
    if not niche_cards:
        return 0.0
    sorted_cards = sorted(niche_cards, key=lambda c: c.id)
    query_tokens = tokenize_query(query_text, query_tags, tag_weight=tag_weight)
    niche_tokens = [
        tok
        for card in sorted_cards
        for tok in tokenize_card(card, tag_weight=tag_weight)
    ]
    vecs, _ = _build_tfidf_vectors([query_tokens, niche_tokens])
    text_sim = cosine_similarity(vecs[0], vecs[1])

    q_tag_set = {t.strip().lower() for t in query_tags if t.strip()}
    n_tag_set = {
        t.strip().lower() for card in sorted_cards for t in card.niche_tags if t.strip()
    }
    if q_tag_set and n_tag_set:
        tag_jaccard = len(q_tag_set & n_tag_set) / len(q_tag_set | n_tag_set)
    else:
        tag_jaccard = 0.0

    return round(max(text_sim, 0.5 * text_sim + 0.5 * tag_jaccard), 4)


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
        vectors, _ = _build_tfidf_vectors(token_lists)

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
