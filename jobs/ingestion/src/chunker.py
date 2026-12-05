"""Deterministic text chunking preserving card_id and chunk index (`card_id#cN`)."""

from __future__ import annotations

from dataclasses import dataclass

from idea_validator_schemas import IdeaCard


@dataclass(frozen=True)
class TextChunk:
    """Single chunk of an IdeaCard ready for embedding and indexing."""

    chunk_id: str  # e.g. card_8f21ab12cd34#c0
    card_id: str
    chunk_index: int
    content: str


def chunk_card(
    card: IdeaCard,
    *,
    max_words: int = 180,
    overlap_words: int = 30,
) -> list[TextChunk]:
    """Split an IdeaCard's text into overlapping chunks while preserving card_id#cN."""
    header = f"{card.name}. {card.summary}"
    body = card.text.strip()
    full_text = body if card.summary.lower() in body.lower() else f"{header} {body}".strip()
    words = full_text.split()
    if not words:
        words = [card.name]

    if len(words) <= max_words:
        return [
            TextChunk(
                chunk_id=f"{card.id}#c0",
                card_id=card.id,
                chunk_index=0,
                content=" ".join(words),
            )
        ]

    step = max(1, max_words - overlap_words)
    chunks: list[TextChunk] = []
    idx = 0
    start = 0
    while start < len(words):
        window = words[start : start + max_words]
        chunks.append(
            TextChunk(
                chunk_id=f"{card.id}#c{idx}",
                card_id=card.id,
                chunk_index=idx,
                content=" ".join(window),
            )
        )
        if start + max_words >= len(words):
            break
        start += step
        idx += 1
    return chunks
