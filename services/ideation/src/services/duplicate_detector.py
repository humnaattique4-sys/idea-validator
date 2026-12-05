"""Duplicate product detector comparing proposed ideas against M6 IdeaCards."""

from __future__ import annotations

from dataclasses import dataclass

from shared.nlp.tfidf import (
    build_tfidf_vectors,
    cosine_similarity,
    jaccard_similarity,
    normalized_name_similarity,
    tokenize_card,
    tokenize_query,
)
from shared.schemas import IdeaCard, IdeatorProposalItem


@dataclass(frozen=True)
class DuplicateMatch:
    """Result when a proposed idea is too similar to an existing M6 product."""

    matched_card_id: str
    matched_product_name: str
    name_similarity: float
    feature_similarity: float


def _is_existing_product_card(card: IdeaCard) -> bool:
    stage = card.stage.strip().lower()
    source = card.source.strip().lower()
    return (stage != "" and stage != "unknown") or source == "producthunt" or (
        card.funding_usd is not None
    )


def find_duplicate_product(
    proposal: IdeatorProposalItem,
    cards: list[IdeaCard],
    *,
    name_threshold: float,
    similarity_threshold: float,
) -> DuplicateMatch | None:
    """Check if proposal is a renamed copy or near-duplicate of an existing M6 product."""
    if not cards:
        return None

    idea_text = (
        f"{proposal.name} {proposal.summary} {proposal.problem} "
        f"{' '.join(proposal.features)}"
    )
    idea_tokens = tokenize_query(idea_text, proposal.niche_tags, tag_weight=2)
    idea_token_set = set(idea_tokens)

    for card in sorted(cards, key=lambda c: c.id):
        name_sim = normalized_name_similarity(proposal.name, card.name)
        if name_sim >= name_threshold:
            return DuplicateMatch(
                matched_card_id=card.id,
                matched_product_name=card.name,
                name_similarity=round(name_sim, 3),
                feature_similarity=0.0,
            )

        if not _is_existing_product_card(card):
            continue

        card_tokens = tokenize_card(card, tag_weight=2)
        vecs, _ = build_tfidf_vectors([idea_tokens, card_tokens])
        tfidf_sim = cosine_similarity(vecs[0], vecs[1]) if len(vecs) == 2 else 0.0
        jacc_sim = jaccard_similarity(idea_token_set, set(card_tokens))
        feature_sim = round(max(tfidf_sim, 0.5 * tfidf_sim + 0.5 * jacc_sim), 3)

        if feature_sim >= similarity_threshold:
            return DuplicateMatch(
                matched_card_id=card.id,
                matched_product_name=card.name,
                name_similarity=round(name_sim, 3),
                feature_similarity=feature_sim,
            )

    return None
