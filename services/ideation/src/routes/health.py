"""Health, readiness, and Prometheus metrics routes for M8 Idea Generator."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status

from prompts.loader import PromptLoader
from services.ideation.src.repositories import (
    IdeationConfigRepository,
    MetricsRepository,
)
from services.ideation.src.services import IdeationService

router = APIRouter(tags=["probes"])


def get_config_repository() -> IdeationConfigRepository:
    return IdeationConfigRepository()


def get_metrics_repository() -> MetricsRepository:
    return MetricsRepository()


@router.get("/health")
def health() -> dict[str, str]:
    """Liveness probe: confirms process is alive."""
    return {"status": "ok", "service": "ideation"}


@router.get("/ready")
def ready(
    repo: Annotated[IdeationConfigRepository, Depends(get_config_repository)],
) -> dict[str, str]:
    """Readiness probe: confirms ideation.yaml, budgets.yaml, and 3 prompts load cleanly."""
    try:
        cfg, budget = repo.load()
        prompts = IdeationService.load_prompts_for_config(
            cfg, PromptLoader(prompts_dir=repo.prompts_dir)
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Ideation service not ready: {exc}",
        ) from exc

    return {
        "status": "ready",
        "service": cfg.service.name,
        "version": cfg.service.version,
        "prompts_loaded": str(len(prompts)),
        "max_rounds": str(cfg.debate.max_rounds),
        "max_cost_usd": str(budget.max_cost_usd),
        "mode": "mock" if cfg.use_mocks else "http",
    }


@router.get("/metrics")
def metrics(
    store: Annotated[MetricsRepository, Depends(get_metrics_repository)],
) -> Response:
    """Expose M8 Prometheus counters."""
    return Response(
        content=store.render_prometheus(),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )
