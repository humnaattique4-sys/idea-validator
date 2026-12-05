"""Health, readiness, and Prometheus metrics routes for M10 Scoring Model service."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status

from services.scorer.src.repositories import MetricsRepository, ScorerConfigRepository

router = APIRouter(tags=["probes"])


def get_config_repository() -> ScorerConfigRepository:
    return ScorerConfigRepository()


def get_metrics_repository() -> MetricsRepository:
    return MetricsRepository()


@router.get("/health")
def health() -> dict[str, str]:
    """Liveness probe: confirms the process is alive."""
    return {"status": "ok", "service": "scorer"}


@router.get("/ready")
def ready(
    repo: Annotated[ScorerConfigRepository, Depends(get_config_repository)],
) -> dict[str, str]:
    """Readiness probe: confirms scorer.yaml is loaded and valid."""
    try:
        cfg = repo.load()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Scorer service not ready: {exc}",
        ) from exc

    model_path = cfg.model.resolved_model_path
    return {
        "status": "ready",
        "service": cfg.service.name,
        "version": cfg.service.version,
        "model_path": model_path,
        "weights_present": str(Path(model_path).exists()).lower(),
        "mode": "mock" if cfg.use_mocks else cfg.model.backend,
    }


@router.get("/metrics")
def metrics(
    store: Annotated[MetricsRepository, Depends(get_metrics_repository)],
) -> Response:
    """Expose M10 Prometheus counters."""
    return Response(
        content=store.render_prometheus(),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )
