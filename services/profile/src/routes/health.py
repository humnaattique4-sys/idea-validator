"""Health, readiness, and Prometheus metrics routes for M2."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from services.profile.src.repositories import CacheProtocol

router = APIRouter(tags=["probes"])


def get_session_factory() -> sessionmaker[Session]:
    """Dependency overridden at FastAPI app creation."""
    raise RuntimeError("Session factory not configured")


def get_cache() -> CacheProtocol:
    """Dependency overridden at FastAPI app creation."""
    raise RuntimeError("Cache repository not configured")


@router.get("/health")
def health() -> dict[str, str]:
    """Liveness probe: confirms the process is alive."""
    return {"status": "ok", "service": "profile"}


@router.get("/ready")
def ready(
    factory: Annotated[sessionmaker[Session], Depends(get_session_factory)],
    cache: Annotated[CacheProtocol, Depends(get_cache)],
) -> dict[str, str]:
    """Readiness probe: confirms Postgres and Redis are reachable."""
    try:
        with factory() as db:
            db.execute(text("SELECT 1"))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Postgres unavailable: {exc}",
        ) from exc

    try:
        if not cache.ping():
            raise RuntimeError("Redis ping returned false")
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Redis unavailable: {exc}",
        ) from exc

    return {
        "status": "ready",
        "service": "profile",
        "postgres": "ok",
        "redis": "ok",
    }


@router.get("/metrics")
def metrics(cache: Annotated[CacheProtocol, Depends(get_cache)]) -> Response:
    """Expose cache hit/miss counters in Prometheus text format."""
    hits = cache.hits
    misses = cache.misses
    total = hits + misses
    hit_rate = (hits / total) if total > 0 else 0.0
    body = (
        "# HELP profile_cache_hits_total Total Redis cache hits in M2\n"
        "# TYPE profile_cache_hits_total counter\n"
        f"profile_cache_hits_total {hits}\n"
        "# HELP profile_cache_misses_total Total Redis cache misses in M2\n"
        "# TYPE profile_cache_misses_total counter\n"
        f"profile_cache_misses_total {misses}\n"
        "# HELP profile_cache_hit_rate Cache hit ratio in M2\n"
        "# TYPE profile_cache_hit_rate gauge\n"
        f"profile_cache_hit_rate {hit_rate:.4f}\n"
    )
    return Response(content=body, media_type="text/plain; version=0.0.4; charset=utf-8")
