"""FastAPI application entrypoint for M6 Knowledge Base."""

from __future__ import annotations

import os

from fastapi import FastAPI

from services.kb.src.config import KBConfig, get_kb_config
from services.kb.src.models_ml import (
    FastCrossEncoderReranker,
    FastQueryEmbedder,
    QueryEmbedder,
    Reranker,
)
from services.kb.src.repositories.cache_repository import KBCacheRepository
from services.kb.src.repositories.kb_repository import KBRepository
from services.kb.src.routes.kb import build_kb_router
from services.kb.src.services.search_service import SearchService


def create_app(
    config: KBConfig | None = None,
    *,
    repo: KBRepository | None = None,
    cache: KBCacheRepository | None = None,
    embedder: QueryEmbedder | None = None,
    reranker: Reranker | None = None,
) -> FastAPI:
    """Create and configure the M6 Knowledge Base FastAPI app."""
    cfg = config or get_kb_config()
    kb_repo = repo or KBRepository(cfg.database_url)
    kb_cache = cache or KBCacheRepository(cfg.redis_url, ttl_seconds=cfg.cache_ttl_seconds)
    kb_embedder = embedder or FastQueryEmbedder(cfg.embed_model)
    kb_reranker = reranker or FastCrossEncoderReranker(cfg.rerank_model)

    search_service = SearchService(
        kb_repo,
        kb_cache,
        kb_embedder,
        kb_reranker,
        rrf_k=cfg.rrf_k,
        candidate_limit=cfg.candidate_limit,
    )

    if os.getenv("KB_WARMUP", "false").strip().lower() == "true":
        kb_embedder.embed_query("warmup")
        kb_reranker.rerank("warmup", ["warmup document"])

    application = FastAPI(
        title="M6 Knowledge Base",
        description="Hybrid search (pgvector + tsvector + RRF + rerank) and IdeaCard API.",
        version="1.0.0",
    )
    application.include_router(build_kb_router(kb_repo, kb_cache, search_service))
    return application


app = create_app()
