"""Health, readiness, and Prometheus metrics routes for M13."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status

from services.agentops.src.repositories import TraceRepository
from services.agentops.src.services import AgentOpsService

router = APIRouter(tags=["probes"])


def get_trace_repo() -> TraceRepository:
    raise RuntimeError("TraceRepository not configured")


def get_agentops_service() -> AgentOpsService:
    raise RuntimeError("AgentOpsService not configured")


@router.get("/health")
def health() -> dict[str, str]:
    """Liveness probe: confirms the process is alive."""
    return {"status": "ok", "service": "agentops"}


@router.get("/ready")
def ready(
    repo: Annotated[TraceRepository, Depends(get_trace_repo)],
) -> dict[str, str]:
    """Readiness probe: confirms Postgres and traces volume are writable."""
    try:
        repo.ensure_storage_ready()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"AgentOps storage unavailable: {exc}",
        ) from exc
    return {"status": "ready", "service": "agentops", "postgres": "ok", "traces_dir": "ok"}


@router.get("/metrics")
def metrics(
    service: Annotated[AgentOpsService, Depends(get_agentops_service)],
) -> Response:
    """Expose Prometheus-format metrics."""
    return Response(
        content=service.render_prometheus_metrics(),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )
