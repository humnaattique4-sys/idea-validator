"""Health, readiness, and Prometheus metrics routes for M7 Niche and Trend Analyst."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status

from services.analyst.src.repositories import (
    AnalystConfigRepository,
    AnalystStateRepository,
    MetricsRepository,
)

router = APIRouter(tags=["probes"])


def get_config_repository() -> AnalystConfigRepository:
    return AnalystConfigRepository()


def get_state_repository() -> AnalystStateRepository:
    return AnalystStateRepository()


def get_metrics_repository() -> MetricsRepository:
    return MetricsRepository()


@router.get("/health")
def health() -> dict[str, str]:
    """Liveness probe: confirms the process is alive."""
    return {"status": "ok", "service": "analyst"}


@router.get("/ready")
def ready(
    repo: Annotated[AnalystConfigRepository, Depends(get_config_repository)],
) -> dict[str, str]:
    """Readiness probe: confirms analyst.yaml is loaded and valid."""
    try:
        cfg = repo.load()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Analyst service not ready: {exc}",
        ) from exc

    return {
        "status": "ready",
        "service": cfg.service.name,
        "version": cfg.service.version,
        "mode": "mock" if cfg.use_mocks else "http",
    }


@router.get("/metrics")
def metrics(
    store: Annotated[MetricsRepository, Depends(get_metrics_repository)],
) -> Response:
    """Expose M7 Prometheus counters."""
    return Response(
        content=store.render_prometheus(),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )
