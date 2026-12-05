"""Postgres + pgvector + tsvector schema and idempotent ingestion repository."""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from jobs.ingestion.src.chunker import TextChunk, chunk_card
from jobs.ingestion.src.dedupe import NormalizedRecord
from jobs.ingestion.src.embedder import Embedder


def get_engine(database_url: str) -> Engine:
    """Create a SQLAlchemy engine for Postgres."""
    return create_engine(database_url, pool_pre_ping=True)


def ensure_schema(engine: Engine, *, embed_dim: int = 384) -> None:
    """Create pgvector extension, KB tables, and indexes idempotently."""
    ddl_statements = [
        "CREATE EXTENSION IF NOT EXISTS vector;",
        """
        CREATE TABLE IF NOT EXISTS cards (
            id VARCHAR(64) PRIMARY KEY,
            name VARCHAR(255) NOT NULL,
            summary TEXT NOT NULL,
            problem TEXT NOT NULL,
            customer TEXT NOT NULL,
            niche_tags JSONB NOT NULL DEFAULT '[]'::jsonb,
            stage VARCHAR(64) NOT NULL DEFAULT 'unknown',
            funding_usd DOUBLE PRECISION NULL,
            source VARCHAR(32) NOT NULL,
            url TEXT NOT NULL,
            url_norm TEXT NOT NULL UNIQUE,
            content_hash VARCHAR(64) NOT NULL UNIQUE,
            published_at VARCHAR(32) NOT NULL,
            fetched_at VARCHAR(32) NOT NULL,
            text TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        """,
        "CREATE INDEX IF NOT EXISTS ix_cards_source ON cards(source);",
        "CREATE INDEX IF NOT EXISTS ix_cards_published_at ON cards(published_at);",
        "CREATE INDEX IF NOT EXISTS ix_cards_niche_tags ON cards USING GIN (niche_tags);",
        """
        CREATE TABLE IF NOT EXISTS card_sources (
            id SERIAL PRIMARY KEY,
            card_id VARCHAR(64) NOT NULL REFERENCES cards(id) ON DELETE CASCADE,
            source VARCHAR(32) NOT NULL,
            source_id VARCHAR(128) NOT NULL,
            raw_url TEXT NOT NULL,
            popularity_score INTEGER NOT NULL DEFAULT 0,
            published_at VARCHAR(32) NOT NULL,
            UNIQUE (source, source_id)
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS niches (
            name VARCHAR(128) PRIMARY KEY,
            display_name VARCHAR(128) NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS niche_stats (
            niche VARCHAR(128) PRIMARY KEY REFERENCES niches(name) ON DELETE CASCADE,
            card_count INTEGER NOT NULL DEFAULT 0,
            avg_age_days DOUBLE PRECISION NOT NULL DEFAULT 0.0,
            sources_json JSONB NOT NULL DEFAULT '{}'::jsonb,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        """,
        f"""
        CREATE TABLE IF NOT EXISTS chunks (
            id VARCHAR(80) PRIMARY KEY,
            card_id VARCHAR(64) NOT NULL REFERENCES cards(id) ON DELETE CASCADE,
            chunk_index INTEGER NOT NULL,
            content TEXT NOT NULL,
            embedding vector({embed_dim}) NOT NULL,
            tsv tsvector GENERATED ALWAYS AS (to_tsvector('english', content)) STORED,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        """,
        "CREATE INDEX IF NOT EXISTS ix_chunks_card_id ON chunks(card_id);",
        "CREATE INDEX IF NOT EXISTS ix_chunks_tsv ON chunks USING GIN (tsv);",
        "CREATE INDEX IF NOT EXISTS ix_chunks_embedding_hnsw ON chunks USING hnsw (embedding vector_cosine_ops);",
        """
        CREATE TABLE IF NOT EXISTS ingestion_runs (
            id SERIAL PRIMARY KEY,
            run_id VARCHAR(64) NOT NULL,
            source VARCHAR(32) NOT NULL,
            added INTEGER NOT NULL DEFAULT 0,
            dropped INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        """,
        "CREATE INDEX IF NOT EXISTS ix_ingestion_runs_run_id ON ingestion_runs(run_id);",
    ]
    with engine.begin() as conn:
        for stmt in ddl_statements:
            conn.execute(text(stmt))


def _format_vector(vec: Sequence[float]) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in vec) + "]"


def ingest_records(
    engine: Engine,
    records: list[NormalizedRecord],
    embedder: Embedder,
    *,
    run_id: str,
    chunk_words: int = 180,
    chunk_overlap_words: int = 30,
    batch_size: int = 64,
) -> dict[str, dict[str, int]]:
    """Idempotently insert unseen cards/chunks, update niches/stats, and log ingestion_runs."""
    stats_by_source: dict[str, dict[str, int]] = defaultdict(lambda: {"added": 0, "dropped": 0})
    if not records:
        return {}

    with engine.connect() as conn:
        existing_urls = {
            row[0] for row in conn.execute(text("SELECT url_norm FROM cards")).fetchall()
        }
        existing_hashes = {
            row[0] for row in conn.execute(text("SELECT content_hash FROM cards")).fetchall()
        }

    new_records: list[NormalizedRecord] = []
    for rec in records:
        if rec.url_norm in existing_urls or rec.content_hash in existing_hashes:
            stats_by_source[rec.card.source]["dropped"] += 1
            continue
        existing_urls.add(rec.url_norm)
        existing_hashes.add(rec.content_hash)
        new_records.append(rec)

    if new_records:
        all_chunks: list[TextChunk] = []
        for rec in new_records:
            all_chunks.extend(
                chunk_card(rec.card, max_words=chunk_words, overlap_words=chunk_overlap_words)
            )

        chunk_embeddings: list[list[float]] = []
        for i in range(0, len(all_chunks), batch_size):
            batch_texts = [c.content for c in all_chunks[i : i + batch_size]]
            chunk_embeddings.extend(embedder.embed(batch_texts))

        with engine.begin() as conn:
            all_niches: set[str] = set()
            for rec in new_records:
                c = rec.card
                all_niches.update(c.niche_tags)
                conn.execute(
                    text(
                        """
                        INSERT INTO cards (
                            id, name, summary, problem, customer, niche_tags, stage,
                            funding_usd, source, url, url_norm, content_hash,
                            published_at, fetched_at, text
                        ) VALUES (
                            :id, :name, :summary, :problem, :customer, CAST(:niche_tags AS jsonb),
                            :stage, :funding_usd, :source, :url, :url_norm, :content_hash,
                            :published_at, :fetched_at, :text
                        )
                        ON CONFLICT (id) DO NOTHING
                        """
                    ),
                    {
                        "id": c.id,
                        "name": c.name,
                        "summary": c.summary,
                        "problem": c.problem,
                        "customer": c.customer,
                        "niche_tags": json.dumps(c.niche_tags),
                        "stage": c.stage,
                        "funding_usd": c.funding_usd,
                        "source": c.source,
                        "url": c.url,
                        "url_norm": rec.url_norm,
                        "content_hash": rec.content_hash,
                        "published_at": c.published_at,
                        "fetched_at": c.fetched_at,
                        "text": c.text,
                    },
                )
                conn.execute(
                    text(
                        """
                        INSERT INTO card_sources (
                            card_id, source, source_id, raw_url, popularity_score, published_at
                        ) VALUES (
                            :card_id, :source, :source_id, :raw_url, :popularity_score, :published_at
                        )
                        ON CONFLICT (source, source_id) DO NOTHING
                        """
                    ),
                    {
                        "card_id": c.id,
                        "source": c.source,
                        "source_id": rec.source_id,
                        "raw_url": c.url,
                        "popularity_score": rec.popularity_score,
                        "published_at": c.published_at,
                    },
                )
                stats_by_source[c.source]["added"] += 1

            for niche in sorted(all_niches):
                conn.execute(
                    text(
                        """
                        INSERT INTO niches (name, display_name)
                        VALUES (:name, :display_name)
                        ON CONFLICT (name) DO NOTHING
                        """
                    ),
                    {"name": niche, "display_name": niche.replace("-", " ").title()},
                )

            for chunk, vec in zip(all_chunks, chunk_embeddings, strict=True):
                conn.execute(
                    text(
                        """
                        INSERT INTO chunks (id, card_id, chunk_index, content, embedding)
                        VALUES (:id, :card_id, :chunk_index, :content, CAST(:embedding AS vector))
                        ON CONFLICT (id) DO NOTHING
                        """
                    ),
                    {
                        "id": chunk.chunk_id,
                        "card_id": chunk.card_id,
                        "chunk_index": chunk.chunk_index,
                        "content": chunk.content,
                        "embedding": _format_vector(vec),
                    },
                )

    refresh_niche_stats(engine)

    with engine.begin() as conn:
        now_utc = datetime.now(UTC)
        for src, counts in sorted(stats_by_source.items()):
            conn.execute(
                text(
                    """
                    INSERT INTO ingestion_runs (run_id, source, added, dropped, created_at)
                    VALUES (:run_id, :source, :added, :dropped, :created_at)
                    """
                ),
                {
                    "run_id": run_id,
                    "source": src,
                    "added": counts["added"],
                    "dropped": counts["dropped"],
                    "created_at": now_utc,
                },
            )

    return dict(stats_by_source)


def refresh_niche_stats(engine: Engine) -> None:
    """Recompute niche_stats from current cards table."""
    today = datetime.now(UTC).date()
    niche_ages: dict[str, list[float]] = defaultdict(list)
    niche_sources: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))

    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT niche_tags, source, published_at FROM cards")
        ).fetchall()

    for niche_tags, source, published_at in rows:
        tags = niche_tags if isinstance(niche_tags, list) else json.loads(niche_tags or "[]")
        try:
            pub_date = datetime.fromisoformat(str(published_at)[:10]).date()
            age_days = max(0.0, float((today - pub_date).days))
        except ValueError:
            age_days = 0.0
        for tag in tags:
            niche_ages[str(tag)].append(age_days)
            niche_sources[str(tag)][str(source)] += 1

    with engine.begin() as conn:
        for niche, ages in niche_ages.items():
            conn.execute(
                text(
                    """
                    INSERT INTO niches (name, display_name)
                    VALUES (:name, :display_name)
                    ON CONFLICT (name) DO NOTHING
                    """
                ),
                {"name": niche, "display_name": niche.replace("-", " ").title()},
            )
            avg_age = sum(ages) / len(ages) if ages else 0.0
            conn.execute(
                text(
                    """
                    INSERT INTO niche_stats (niche, card_count, avg_age_days, sources_json, updated_at)
                    VALUES (:niche, :card_count, :avg_age_days, CAST(:sources_json AS jsonb), NOW())
                    ON CONFLICT (niche) DO UPDATE SET
                        card_count = EXCLUDED.card_count,
                        avg_age_days = EXCLUDED.avg_age_days,
                        sources_json = EXCLUDED.sources_json,
                        updated_at = NOW()
                    """
                ),
                {
                    "niche": niche,
                    "card_count": len(ages),
                    "avg_age_days": round(avg_age, 2),
                    "sources_json": json.dumps(dict(niche_sources[niche])),
                },
            )
