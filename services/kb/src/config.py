"""Configuration for M6 Knowledge Base service."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class KBConfig:
    """Runtime settings for M6 Knowledge Base."""

    database_url: str
    redis_url: str
    cache_ttl_seconds: int
    embed_model: str
    rerank_model: str
    rrf_k: int
    candidate_limit: int


def get_kb_config() -> KBConfig:
    """Load KBConfig from environment variables."""
    return KBConfig(
        database_url=os.getenv(
            "DATABASE_URL",
            "postgresql+psycopg://postgres:postgres@localhost:5432/idea_validator",
        ),
        redis_url=os.getenv("REDIS_URL", "redis://localhost:6379/0"),
        cache_ttl_seconds=int(os.getenv("KB_CACHE_TTL_SECONDS", "600")),
        embed_model=os.getenv("EMBED_MODEL", "BAAI/bge-small-en-v1.5"),
        rerank_model=os.getenv("RERANK_MODEL", "Xenova/ms-marco-MiniLM-L-6-v2"),
        rrf_k=int(os.getenv("RRF_K", "60")),
        candidate_limit=int(os.getenv("KB_CANDIDATE_LIMIT", "50")),
    )
