"""Health, readiness, and Prometheus metrics routes for M12 Critic and Guardrails."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status

from services.critic.src.repositories import CriticConfigRepository, MetricsRepository

router = APIRouter(tags=["probes"])


def get_config_repository() -> CriticConfigRepository:
    """Dependency placeholder overridden at FastAPI startup."""
    return CriticConfigRepository()


def get_metrics_repository() -> MetricsRepository:
    """Dependency placeholder overridden at FastAPI startup."""
    return MetricsRepository()


@router.get("/health")
def health() -> dict[str, str]:
    """Liveness probe: confirms the process is alive."""
    return {"status": "ok", "service": "critic"}


@router.get("/ready")
def ready(
    repo: Annotated[CriticConfigRepository, Depends(get_config_repository)],
) -> dict[str, str]:
    """Readiness probe: confirms critic.yaml and budgets.yaml are loaded and valid."""
    try:
        critic_cfg, budget_cfg = repo.load()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Critic service not ready: {exc}",
        ) from exc

    return {
        "status": "ready",
        "service": critic_cfg.service.name,
        "version": critic_cfg.service.version,
        "max_cost_usd": str(budget_cfg.max_cost_usd),
        "mode": "mock" if critic_cfg.use_mocks else "http",
    }


@router.get("/metrics")
def metrics(
    store: Annotated[MetricsRepository, Depends(get_metrics_repository)],
) -> Response:
    """Expose M12 guardrail counters in Prometheus text format."""
    return Response(
        content=store.render_prometheus(),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )
