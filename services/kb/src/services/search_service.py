"""Hybrid search (pgvector + tsvector + RRF + cross-encoder rerank) service."""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Literal

from idea_validator_schemas import (
    EvidenceItem,
    SearchFilters,
    SearchRequest,
    SearchResponse,
)

from services.kb.src.models_ml import QueryEmbedder, Reranker
from services.kb.src.repositories.cache_repository import KBCacheRepository
from services.kb.src.repositories.kb_repository import ChunkCandidate, KBRepository

SearchMode = Literal["hybrid", "vector", "keyword"]


def reciprocal_rank_fusion(
    vector_hits: list[ChunkCandidate],
    keyword_hits: list[ChunkCandidate],
    *,
    k: int = 60,
    limit: int = 50,
) -> list[ChunkCandidate]:
    """Combine vector and full-text candidate lists using Reciprocal Rank Fusion."""
    scores: dict[str, float] = {}
    by_id: dict[str, ChunkCandidate] = {}

    for rank, cand in enumerate(vector_hits, start=1):
        by_id[cand.evidence_id] = cand
        scores[cand.evidence_id] = scores.get(cand.evidence_id, 0.0) + 1.0 / (k + rank)

    for rank, cand in enumerate(keyword_hits, start=1):
        by_id.setdefault(cand.evidence_id, cand)
        scores[cand.evidence_id] = scores.get(cand.evidence_id, 0.0) + 1.0 / (k + rank)

    ranked_ids = sorted(scores, key=lambda eid: scores[eid], reverse=True)[:limit]
    return [
        ChunkCandidate(
            evidence_id=eid,
            card_id=by_id[eid].card_id,
            quote=by_id[eid].quote,
            source=by_id[eid].source,
            url=by_id[eid].url,
            score=scores[eid],
        )
        for eid in ranked_ids
    ]


class SearchService:
    """Orchestrates cached hybrid retrieval, RRF, and cross-encoder reranking."""

    def __init__(
        self,
        repo: KBRepository,
        cache: KBCacheRepository,
        embedder: QueryEmbedder,
        reranker: Reranker,
        *,
        rrf_k: int = 60,
        candidate_limit: int = 50,
    ) -> None:
        self._repo = repo
        self._cache = cache
        self._embedder = embedder
        self._reranker = reranker
        self._rrf_k = rrf_k
        self._candidate_limit = candidate_limit

    def search(
        self,
        request: SearchRequest,
        *,
        mode: SearchMode = "hybrid",
        use_cache: bool = True,
    ) -> SearchResponse:
        t0 = time.perf_counter()
        self._cache.search_requests_total += 1

        raw_filters = (
            request.filters.model_dump(mode="python", exclude_none=True)
            if isinstance(request.filters, SearchFilters)
            else dict(request.filters)
        )
        # M3's established client sends niche_tags and top_k inside `filters`.
        # Normalize those aliases here while keeping SearchFilters strict elsewhere.
        nested_top_k = raw_filters.pop("top_k", request.top_k)
        if "niche_tags" in raw_filters and "niche" not in raw_filters:
            raw_filters["niche"] = raw_filters.pop("niche_tags")
        filters = SearchFilters.model_validate(raw_filters)
        top_k = int(nested_top_k)
        cache_key = self._cache.build_search_key(
            request.query, filters.model_dump(mode="json"), top_k
        )

        if use_cache and mode == "hybrid":
            cached = self._cache.get_cached_search(cache_key)
            if cached is not None:
                self._cache.search_cache_hits_total += 1
                latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                self._cache.search_latency_ms_sum += latency_ms
                self._cache.search_latency_count += 1
                cached["cache_hit"] = True
                cached["latency_ms"] = latency_ms
                return SearchResponse.model_validate(cached)

        self._cache.search_cache_misses_total += 1

        if mode == "vector":
            qvec = self._embedder.embed_query(request.query)
            candidates = self._repo.vector_search(
                qvec, filters, limit=max(top_k, self._candidate_limit)
            )
        elif mode == "keyword":
            candidates = self._repo.keyword_search(
                request.query, filters, limit=max(top_k, self._candidate_limit)
            )
        else:
            qvec = self._embedder.embed_query(request.query)
            vec_hits = self._repo.vector_search(qvec, filters, limit=self._candidate_limit)
            fts_hits = self._repo.keyword_search(
                request.query, filters, limit=self._candidate_limit
            )
            fused = reciprocal_rank_fusion(
                vec_hits, fts_hits, k=self._rrf_k, limit=self._candidate_limit
            )
            if fused:
                rerank_scores = self._reranker.rerank(
                    request.query, [c.quote[:400] for c in fused]
                )
                scored = sorted(
                    zip(fused, rerank_scores, strict=True),
                    key=lambda pair: pair[1],
                    reverse=True,
                )
                candidates = [pair[0] for pair in scored]
            else:
                candidates = []

        now_iso = datetime.now(UTC).isoformat()
        items = [
            EvidenceItem(
                evidence_id=c.evidence_id,
                card_id=c.card_id,
                quote=c.quote[:800],
                source=c.source,
                url=c.url,
                retrieved_at=now_iso,
            )
            for c in candidates[:top_k]
        ]

        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        self._cache.search_latency_ms_sum += latency_ms
        self._cache.search_latency_count += 1

        response = SearchResponse(
            items=items,
            total=len(items),
            cache_hit=False,
            latency_ms=latency_ms,
        )
        if use_cache and mode == "hybrid":
            self._cache.set_cached_search(cache_key, response.model_dump(mode="json"))
        return response
