"""Health, readiness, and Prometheus metrics routes for M3 Orchestrator."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status

from services.orchestrator.src.repositories import (
    MetricsRepository,
    OrchestratorConfigRepository,
    RunRepository,
)

router = APIRouter(tags=["probes"])


def get_config_repository() -> OrchestratorConfigRepository:
    return OrchestratorConfigRepository()


def get_run_repository() -> RunRepository:
    return RunRepository()


def get_metrics_repository() -> MetricsRepository:
    return MetricsRepository()


@router.get("/health")
def health() -> dict[str, str]:
    """Liveness probe: confirms process is alive."""
    return {"status": "ok", "service": "orchestrator"}


@router.get("/ready")
def ready(
    repo: Annotated[OrchestratorConfigRepository, Depends(get_config_repository)],
) -> dict[str, str]:
    """Readiness probe: confirms orchestrator.yaml and budgets.yaml are valid."""
    try:
        cfg, budget = repo.load()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Orchestrator not ready: {exc}",
        ) from exc

    return {
        "status": "ready",
        "service": cfg.service.name,
        "version": cfg.service.version,
        "max_cost_usd": str(budget.max_cost_usd),
        "max_steps": str(budget.max_steps),
        "max_tokens": str(budget.max_tokens),
        "mode": "mock" if cfg.use_mocks else "http",
    }


@router.get("/metrics")
def metrics(
    store: Annotated[MetricsRepository, Depends(get_metrics_repository)],
) -> Response:
    """Expose M3 Orchestrator Prometheus counters."""
    return Response(
        content=store.render_prometheus(),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )
