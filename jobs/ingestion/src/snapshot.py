"""Snapshot export (cards.jsonl + Member 1 fine-tuning JSONL)."""

from __future__ import annotations

import json
from pathlib import Path

from idea_validator_schemas import IdeaCard
from sqlalchemy import text
from sqlalchemy.engine import Engine


def export_cards_snapshot(engine: Engine, output_path: Path) -> int:
    """Export all cards from Postgres to a JSONL snapshot file. Returns count written."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                """
                SELECT id, name, summary, problem, customer, niche_tags, stage,
                       funding_usd, source, url, published_at, fetched_at, text
                FROM cards
                ORDER BY id ASC
                """
            )
        ).fetchall()

    count = 0
    with output_path.open("w", encoding="utf-8") as fh:
        for r in rows:
            tags = r[5] if isinstance(r[5], list) else json.loads(r[5] or "[]")
            card = IdeaCard(
                id=r[0],
                name=r[1],
                summary=r[2],
                problem=r[3],
                customer=r[4],
                niche_tags=tags,
                stage=r[6],
                funding_usd=r[7],
                source=r[8],
                url=r[9],
                published_at=r[10],
                fetched_at=r[11],
                text=r[12],
            )
            fh.write(card.model_dump_json() + "\n")
            count += 1
    return count


def export_finetune_cards(
    engine: Engine, output_path: Path, *, min_text_chars: int = 40
) -> int:
    """Export clean IdeaCard examples for Member 1's fine-tuning pipeline."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                """
                SELECT id, name, summary, problem, customer, niche_tags, stage,
                       funding_usd, source, url, published_at, fetched_at, text
                FROM cards
                WHERE length(text) >= :min_chars
                ORDER BY published_at DESC, id ASC
                """
            ),
            {"min_chars": min_text_chars},
        ).fetchall()

    count = 0
    with output_path.open("w", encoding="utf-8") as fh:
        for r in rows:
            tags = r[5] if isinstance(r[5], list) else json.loads(r[5] or "[]")
            record = {
                "card_id": r[0],
                "name": r[1],
                "summary": r[2],
                "problem": r[3],
                "customer": r[4],
                "niche_tags": tags,
                "stage": r[6],
                "funding_usd": r[7],
                "source": r[8],
                "url": r[9],
                "published_at": r[10],
                "text": r[12],
            }
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
            count += 1
    return count
