"""Pure-Python deterministic TF-IDF and similarity utilities for M7 and M8."""

from __future__ import annotations

import math
import re
from collections import Counter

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


def _tokenize_plain(text: str) -> list[str]:
    return [
        tok
        for tok in re.findall(r"[a-z0-9]{2,}", text.lower())
        if tok not in _STOPWORDS and not tok.isdigit()
    ]


def tokenize_card(card: IdeaCard, tag_weight: int = 2) -> list[str]:
    """Extract deterministic normalized tokens from card text and boosted niche_tags."""
    base_text = f"{card.name} {card.summary} {card.problem} {card.customer} {card.text}"
    words = _tokenize_plain(base_text)
    tag_tokens: list[str] = []
    for tag in sorted(card.niche_tags):
        parts = _tokenize_plain(tag)
        for _ in range(max(1, tag_weight)):
            tag_tokens.extend(parts)
    return words + tag_tokens


def tokenize_query(text: str, niche_tags: list[str], tag_weight: int = 2) -> list[str]:
    """Extract normalized tokens for matching an idea or query against niches."""
    words = _tokenize_plain(text)
    tag_tokens: list[str] = []
    for tag in sorted(niche_tags):
        parts = _tokenize_plain(tag)
        for _ in range(max(1, tag_weight)):
            tag_tokens.extend(parts)
    return words + tag_tokens


def build_tfidf_vectors(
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


def jaccard_similarity(tokens_a: set[str], tokens_b: set[str]) -> float:
    """Compute deterministic Jaccard similarity between two token sets."""
    if not tokens_a or not tokens_b:
        return 0.0
    union = tokens_a | tokens_b
    return round(len(tokens_a & tokens_b) / len(union), 4) if union else 0.0


def normalized_name_similarity(name_a: str, name_b: str) -> float:
    """Compare two product names via normalized alphanumeric + character 3-gram Jaccard."""
    norm_a = re.sub(r"[^a-z0-9]", "", name_a.lower())
    norm_b = re.sub(r"[^a-z0-9]", "", name_b.lower())
    if not norm_a or not norm_b:
        return 0.0
    if norm_a == norm_b:
        return 1.0
    grams_a = {norm_a[i : i + 3] for i in range(max(1, len(norm_a) - 2))}
    grams_b = {norm_b[i : i + 3] for i in range(max(1, len(norm_b) - 2))}
    word_a = set(re.findall(r"[a-z0-9]{2,}", name_a.lower()))
    word_b = set(re.findall(r"[a-z0-9]{2,}", name_b.lower()))
    return max(jaccard_similarity(grams_a, grams_b), jaccard_similarity(word_a, word_b))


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
    vecs, _ = build_tfidf_vectors([query_tokens, niche_tokens])
    text_sim = cosine_similarity(vecs[0], vecs[1])

    q_tag_set = {t.strip().lower() for t in query_tags if t.strip()}
    n_tag_set = {
        t.strip().lower() for card in sorted_cards for t in card.niche_tags if t.strip()
    }
    tag_jaccard = jaccard_similarity(q_tag_set, n_tag_set)

    return round(max(text_sim, 0.5 * text_sim + 0.5 * tag_jaccard), 4)
