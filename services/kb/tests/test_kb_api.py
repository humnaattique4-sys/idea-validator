"""Unit tests for M6 Knowledge Base service (RRF, search, cache, /cards, /stats)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from fastapi.testclient import TestClient
from idea_validator_schemas import IdeaCard, SearchFilters

from services.kb.src.main import create_app
from services.kb.src.repositories.cache_repository import KBCacheRepository
from services.kb.src.repositories.kb_repository import ChunkCandidate
from services.kb.src.services.search_service import reciprocal_rank_fusion


class _FakeEmbedder:
    def embed_query(self, query: str) -> list[float]:
        return [0.1] * 384


class _FakeReranker:
    def rerank(self, query: str, documents: Sequence[str]) -> list[float]:
        # Score higher if query token appears in document
        q_tokens = set(query.lower().split())
        return [
            float(sum(1 for t in q_tokens if t in doc.lower())) for doc in documents
        ]


class _FakeCache(KBCacheRepository):
    def __init__(self) -> None:
        super().__init__(redis_url="", ttl_seconds=60)
        self._store: dict[str, dict[str, Any]] = {}

    def ping(self) -> bool:
        return True

    def get_cached_search(self, key: str) -> dict[str, Any] | None:
        return self._store.get(key)

    def set_cached_search(self, key: str, payload: dict[str, Any]) -> None:
        self._store[key] = payload


class _FakeRepo:
    def __init__(self) -> None:
        self.cards = [
            IdeaCard(
                id="card_aaa111",
                name="FastTable Export",
                summary="One-click Parquet export for university portals.",
                problem="Exporting large tables is slow.",
                customer="Students",
                niche_tags=["devtools", "analytics"],
                stage="launched",
                funding_usd=None,
                source="hackernews",
                url="https://fasttable.dev",
                published_at="2026-12-04",
                fetched_at="2026-12-05",
                text="FastTable Export makes CSV and Parquet exports fast.",
            ),
            IdeaCard(
                id="card_bbb222",
                name="GuardRail WAF",
                summary="Reverse proxy WAF for self-hosted apps.",
                problem="Self-hosted apps need simple WAF rules.",
                customer="Developers",
                niche_tags=["security", "infrastructure"],
                stage="open_source",
                funding_usd=None,
                source="github",
                url="https://github.com/org/guardrail-waf",
                published_at="2026-12-01",
                fetched_at="2026-12-05",
                text="GuardRail WAF protects APIs against prompt injection and SQLi.",
            ),
        ]

    def ping(self) -> bool:
        return True

    def vector_search(
        self, query_vector: Sequence[float], filters: SearchFilters, *, limit: int = 50
    ) -> list[ChunkCandidate]:
        return [
            ChunkCandidate(
                evidence_id="card_bbb222#c0",
                card_id="card_bbb222",
                quote="GuardRail WAF protects APIs.",
                source="github",
                url="https://github.com/org/guardrail-waf",
                score=0.72,
            ),
            ChunkCandidate(
                evidence_id="card_aaa111#c0",
                card_id="card_aaa111",
                quote="FastTable Export makes CSV and Parquet exports fast.",
                source="hackernews",
                url="https://fasttable.dev",
                score=0.69,
            ),
        ]

    def keyword_search(
        self, query: str, filters: SearchFilters, *, limit: int = 50
    ) -> list[ChunkCandidate]:
        return [
            ChunkCandidate(
                evidence_id="card_aaa111#c0",
                card_id="card_aaa111",
                quote="FastTable Export makes CSV and Parquet exports fast.",
                source="hackernews",
                url="https://fasttable.dev",
                score=0.95,
            )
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
        filtered = self.cards
        if source:
            filtered = [c for c in filtered if c.source == source]
        if niche:
            filtered = [c for c in filtered if niche.lower() in c.niche_tags]
        return filtered[offset : offset + limit], len(filtered)

    def get_card(self, card_id: str) -> IdeaCard | None:
        return next((c for c in self.cards if c.id == card_id), None)

    def get_stats(self) -> dict[str, Any]:
        return {
            "total_cards": len(self.cards),
            "total_chunks": 2,
            "cards_per_source": {"github": 1, "hackernews": 1},
            "freshness": {"min_age_days": 1, "median_age_days": 2.5, "max_age_days": 4},
            "niche_coverage": {"distinct_niches": 4, "top_niches": []},
        }


def test_reciprocal_rank_fusion_combines_ranks() -> None:
    v = [
        ChunkCandidate("a#c0", "a", "q1", "hn", "https://a.com", 0.9),
        ChunkCandidate("b#c0", "b", "q2", "hn", "https://b.com", 0.8),
    ]
    k = [
        ChunkCandidate("b#c0", "b", "q2", "hn", "https://b.com", 0.95),
    ]
    fused = reciprocal_rank_fusion(v, k, k=60, limit=10)
    assert fused[0].evidence_id == "b#c0"


def test_search_reranks_and_caches() -> None:
    app = create_app(
        repo=_FakeRepo(),  # type: ignore[arg-type]
        cache=_FakeCache(),
        embedder=_FakeEmbedder(),
        reranker=_FakeReranker(),
    )
    client = TestClient(app)

    r1 = client.post("/search", json={"query": "parquet export", "top_k": 5})
    assert r1.status_code == 200
    body1 = r1.json()
    assert body1["cache_hit"] is False
    assert body1["items"][0]["evidence_id"] == "card_aaa111#c0"

    r2 = client.post("/search", json={"query": "parquet export", "top_k": 5})
    assert r2.status_code == 200
    assert r2.json()["cache_hit"] is True

    metrics = client.get("/metrics").text
    assert "kb_search_cache_hits_total 1" in metrics
    assert "kb_search_cache_misses_total 1" in metrics


def test_cards_list_get_and_stats() -> None:
    app = create_app(
        repo=_FakeRepo(),  # type: ignore[arg-type]
        cache=_FakeCache(),
        embedder=_FakeEmbedder(),
        reranker=_FakeReranker(),
    )
    client = TestClient(app)

    res = client.get("/cards?source=github&limit=10&offset=0")
    assert res.status_code == 200
    assert res.json()["total"] == 1
    assert res.json()["cards"][0]["id"] == "card_bbb222"

    single = client.get("/cards/card_aaa111")
    assert single.status_code == 200
    assert single.json()["name"] == "FastTable Export"

    missing = client.get("/cards/card_missing")
    assert missing.status_code == 404

    stats = client.get("/stats")
    assert stats.status_code == 200
    assert stats.json()["total_cards"] == 2
