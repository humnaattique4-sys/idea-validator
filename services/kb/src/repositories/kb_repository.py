"""Postgres + pgvector + tsvector repository for M6 Knowledge Base."""

from __future__ import annotations

import json
import re
import statistics
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from idea_validator_schemas import IdeaCard, SearchFilters
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine


@dataclass(frozen=True)
class ChunkCandidate:
    """Candidate chunk returned by vector or full-text retrieval."""

    evidence_id: str
    card_id: str
    quote: str
    source: str
    url: str
    score: float


def _format_vector(vec: Sequence[float]) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in vec) + "]"


def _build_filter_sql(filters: SearchFilters) -> tuple[str, dict[str, Any]]:
    clauses: list[str] = []
    params: dict[str, Any] = {}
    if filters.source:
        clauses.append("c.source = ANY(:sources)")
        params["sources"] = list(filters.source)
    if filters.niche:
        # Match any requested niche tag in JSONB array
        clauses.append("c.niche_tags ?| :niches")
        params["niches"] = [n.lower() for n in filters.niche]
    if filters.date_from:
        clauses.append("c.published_at >= :date_from")
        params["date_from"] = filters.date_from
    if filters.date_to:
        clauses.append("c.published_at <= :date_to")
        params["date_to"] = filters.date_to
    where_sql = (" AND " + " AND ".join(clauses)) if clauses else ""
    return where_sql, params


def _row_to_card(row: Sequence[Any]) -> IdeaCard:
    tags = row[5] if isinstance(row[5], list) else json.loads(row[5] or "[]")
    return IdeaCard(
        id=row[0],
        name=row[1],
        summary=row[2],
        problem=row[3],
        customer=row[4],
        niche_tags=tags,
        stage=row[6],
        funding_usd=row[7],
        source=row[8],
        url=row[9],
        published_at=row[10],
        fetched_at=row[11],
        text=row[12],
    )


class KBRepository:
    """Data access layer for cards, chunks, and KB statistics."""

    def __init__(self, database_url: str) -> None:
        self._engine: Engine = create_engine(database_url, pool_pre_ping=True)

    def ping(self) -> bool:
        with self._engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True

    def vector_search(
        self,
        query_vector: Sequence[float],
        filters: SearchFilters,
        *,
        limit: int = 50,
    ) -> list[ChunkCandidate]:
        where_sql, params = _build_filter_sql(filters)
        params["qvec"] = _format_vector(query_vector)
        params["limit"] = limit

        sql = f"""
            SELECT ch.id, ch.card_id, ch.content, c.source, c.url,
                   1.0 - (ch.embedding <=> CAST(:qvec AS vector)) AS sim
            FROM chunks ch
            JOIN cards c ON c.id = ch.card_id
            WHERE 1=1 {where_sql}
            ORDER BY ch.embedding <=> CAST(:qvec AS vector) ASC
            LIMIT :limit
        """
        with self._engine.connect() as conn:
            rows = conn.execute(text(sql), params).fetchall()
        return [
            ChunkCandidate(
                evidence_id=r[0],
                card_id=r[1],
                quote=r[2],
                source=r[3],
                url=r[4],
                score=float(r[5]),
            )
            for r in rows
        ]

    def keyword_search(
        self,
        query: str,
        filters: SearchFilters,
        *,
        limit: int = 50,
    ) -> list[ChunkCandidate]:
        where_sql, params = _build_filter_sql(filters)
        tokens = re.findall(r"[A-Za-z0-9]+", query)
        or_query = " OR ".join(tokens) if tokens else query
        params["query"] = or_query
        params["limit"] = limit

        sql = f"""
            SELECT ch.id, ch.card_id, ch.content, c.source, c.url,
                   ts_rank_cd(ch.tsv, websearch_to_tsquery('english', :query)) AS rank_score
            FROM chunks ch
            JOIN cards c ON c.id = ch.card_id
            WHERE ch.tsv @@ websearch_to_tsquery('english', :query) {where_sql}
            ORDER BY rank_score DESC
            LIMIT :limit
        """
        with self._engine.connect() as conn:
            rows = conn.execute(text(sql), params).fetchall()
        return [
            ChunkCandidate(
                evidence_id=r[0],
                card_id=r[1],
                quote=r[2],
                source=r[3],
                url=r[4],
                score=float(r[5]),
            )
            for r in rows
        ]

    def list_cards(
        self,
        *,
        source: str | None = None,
        niche: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[IdeaCard], int]:
        filters = SearchFilters(
            source=[source] if source else None,
            niche=[niche] if niche else None,
            date_from=date_from,
            date_to=date_to,
        )
        where_sql, params = _build_filter_sql(filters)
        count_sql = f"SELECT COUNT(*) FROM cards c WHERE 1=1 {where_sql}"
        data_sql = f"""
            SELECT c.id, c.name, c.summary, c.problem, c.customer, c.niche_tags,
                   c.stage, c.funding_usd, c.source, c.url, c.published_at,
                   c.fetched_at, c.text
            FROM cards c
            WHERE 1=1 {where_sql}
            ORDER BY c.published_at DESC, c.id ASC
            LIMIT :limit OFFSET :offset
        """
        with self._engine.connect() as conn:
            total = int(conn.execute(text(count_sql), params).scalar() or 0)
            rows = conn.execute(
                text(data_sql), {**params, "limit": limit, "offset": offset}
            ).fetchall()
        return [_row_to_card(r) for r in rows], total

    def get_card(self, card_id: str) -> IdeaCard | None:
        sql = """
            SELECT id, name, summary, problem, customer, niche_tags, stage,
                   funding_usd, source, url, published_at, fetched_at, text
            FROM cards
            WHERE id = :card_id
        """
        with self._engine.connect() as conn:
            row = conn.execute(text(sql), {"card_id": card_id}).fetchone()
        return _row_to_card(row) if row is not None else None

    def get_stats(self) -> dict[str, Any]:
        today = datetime.now(UTC).date()
        with self._engine.connect() as conn:
            total_chunks = int(conn.execute(text("SELECT COUNT(*) FROM chunks")).scalar() or 0)
            rows = conn.execute(
                text("SELECT source, niche_tags, published_at FROM cards")
            ).fetchall()

        source_counts: Counter[str] = Counter()
        niche_counts: Counter[str] = Counter()
        ages: list[int] = []
        for src, niche_tags, published_at in rows:
            source_counts[str(src)] += 1
            tags = niche_tags if isinstance(niche_tags, list) else json.loads(niche_tags or "[]")
            for t in tags:
                niche_counts[str(t)] += 1
            try:
                pub = date.fromisoformat(str(published_at)[:10])
                ages.append(max(0, (today - pub).days))
            except ValueError:
                ages.append(0)

        return {
            "total_cards": len(rows),
            "total_chunks": total_chunks,
            "cards_per_source": dict(sorted(source_counts.items())),
            "freshness": {
                "min_age_days": min(ages) if ages else 0,
                "median_age_days": round(float(statistics.median(ages)), 1) if ages else 0.0,
                "max_age_days": max(ages) if ages else 0,
            },
            "niche_coverage": {
                "distinct_niches": len(niche_counts),
                "top_niches": [
                    {"niche": n, "count": c} for n, c in niche_counts.most_common(15)
                ],
            },
        }
