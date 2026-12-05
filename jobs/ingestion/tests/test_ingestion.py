"""Unit tests for M6i normalization, deduplication, chunking, and drift reporting."""

from __future__ import annotations

from jobs.ingestion.src.chunker import chunk_card
from jobs.ingestion.src.dedupe import (
    clean_text,
    deduplicate_records,
    normalize_url,
    raw_item_to_record,
)
from jobs.ingestion.src.embedder import DeterministicHashEmbedder


def test_clean_text_strips_html_and_entities() -> None:
    raw = "Hello &amp; welcome!<p>Built for <b>devs</b>&#x27; workflows&#x2F;CI."
    assert clean_text(raw) == "Hello & welcome! Built for devs' workflows/CI."


def test_normalize_url_strips_tracking_and_www() -> None:
    u1 = "https://www.producthunt.com/products/alsona/?utm_source=api&utm_medium=v2"
    u2 = "https://producthunt.com/products/alsona"
    assert normalize_url(u1) == normalize_url(u2)


def test_deduplicate_records_catches_url_and_content_duplicates() -> None:
    r1 = raw_item_to_record(
        {
            "source": "hackernews",
            "source_id": "hn_1",
            "title": "Show HN: FastTable Export",
            "url": "https://fasttable.dev/?utm_source=hn",
            "text": "One-click CSV and Parquet export for large tables.",
            "published_at": "2026-12-04",
        }
    )
    r2 = raw_item_to_record(
        {
            "source": "producthunt",
            "source_id": "ph_1",
            "name": "FastTable Export",
            "summary": "One-click CSV and Parquet export for large tables.",
            "url": "https://www.fasttable.dev/",
            "published_at": "2026-12-04",
        }
    )
    assert r1 is not None and r2 is not None
    unique, dropped = deduplicate_records([r1, r2])
    assert len(unique) == 1
    assert dropped == 1
    assert unique[0].card.id.startswith("card_")


def test_chunk_card_preserves_card_id_and_index() -> None:
    long_text = " ".join(f"word{i}" for i in range(420))
    rec = raw_item_to_record(
        {
            "source": "github",
            "source_id": "gh_1",
            "name": "org/longrepo",
            "summary": "A long repository description",
            "url": "https://github.com/org/longrepo",
            "text": long_text,
            "published_at": "2026-12-01",
        }
    )
    assert rec is not None
    chunks = chunk_card(rec.card, max_words=180, overlap_words=30)
    assert len(chunks) >= 3
    assert [c.chunk_id for c in chunks] == [f"{rec.card.id}#c{i}" for i in range(len(chunks))]
    assert all(c.card_id == rec.card.id for c in chunks)


def test_hash_embedder_dimension_and_normalization() -> None:
    emb = DeterministicHashEmbedder(384)
    vecs = emb.embed(["fasttable export parquet", "kubernetes cost optimizer"])
    assert len(vecs) == 2
    assert len(vecs[0]) == 384
    norm_sq = sum(v * v for v in vecs[0])
    assert abs(norm_sq - 1.0) < 1e-5
