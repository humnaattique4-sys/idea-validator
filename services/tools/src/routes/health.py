"""Health, readiness, and Prometheus metrics routes for M5 Tool Layer."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status

from services.tools.src.repositories import ToolsStoreProtocol
from services.tools.src.services import FetchService

router = APIRouter(tags=["probes"])


def get_store() -> ToolsStoreProtocol:
    raise RuntimeError("ToolsStoreProtocol not configured")


def get_fetch_service() -> FetchService:
    raise RuntimeError("FetchService not configured")


@router.get("/health")
def health() -> dict[str, str]:
    """Liveness probe: confirms the process is alive."""
    return {"status": "ok", "service": "tools"}


@router.get("/ready")
def ready(store: Annotated[ToolsStoreProtocol, Depends(get_store)]) -> dict[str, str]:
    """Readiness probe: confirms Redis is reachable."""
    try:
        if not store.ping():
            raise RuntimeError("Redis ping returned false")
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Redis unavailable: {exc}",
        ) from exc
    return {"status": "ready", "service": "tools", "redis": "ok"}


@router.get("/metrics")
def metrics(service: Annotated[FetchService, Depends(get_fetch_service)]) -> Response:
    """Expose M5 Prometheus counters including blocked/stripped injections."""
    m = service.metrics
    body = (
        "# HELP tools_cache_hits_total Total response cache hits\n"
        "# TYPE tools_cache_hits_total counter\n"
        f"tools_cache_hits_total {m.cache_hits}\n"
        "# HELP tools_cache_misses_total Total response cache misses\n"
        "# TYPE tools_cache_misses_total counter\n"
        f"tools_cache_misses_total {m.cache_misses}\n"
        "# HELP tools_rate_limited_total Total requests rejected by domain rate limit\n"
        "# TYPE tools_rate_limited_total counter\n"
        f"tools_rate_limited_total {m.rate_limited}\n"
        "# HELP tools_robots_denied_total Total requests blocked by robots.txt\n"
        "# TYPE tools_robots_denied_total counter\n"
        f"tools_robots_denied_total {m.robots_denied}\n"
        "# HELP tools_budget_refused_total Total requests refused by M13 page budget\n"
        "# TYPE tools_budget_refused_total counter\n"
        f"tools_budget_refused_total {m.budget_refused}\n"
        "# HELP tools_allowlist_denied_total Total requests blocked by domain allow-list\n"
        "# TYPE tools_allowlist_denied_total counter\n"
        f"tools_allowlist_denied_total {m.allowlist_denied}\n"
        "# HELP tools_sanitiser_stripped_total Total injection/hidden HTML blocks stripped\n"
        "# TYPE tools_sanitiser_stripped_total counter\n"
        f"tools_sanitiser_stripped_total {m.sanitiser_stripped}\n"
    )
    return Response(content=body, media_type="text/plain; version=0.0.4; charset=utf-8")
