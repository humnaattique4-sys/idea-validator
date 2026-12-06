"""HTTP routes for M13 AgenticOps: trace, budget, registry, and event counters."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field

from libs.schemas import RunTraceResponse, TraceCreateResponse, TraceRecord
from services.agentops.src.routes.health import get_agentops_service
from services.agentops.src.services import AgentOpsService

router = APIRouter(tags=["agentops"])


class MetricEventPayload(BaseModel):
    """Optional counter increment for approvals or blocked injections."""

    model_config = ConfigDict(extra="forbid")

    approvals: int = Field(default=0, ge=0)
    blocked_injections: int = Field(default=0, ge=0)


@router.post("/trace", response_model=TraceCreateResponse, status_code=status.HTTP_201_CREATED)
def post_trace(
    record: TraceRecord,
    service: Annotated[AgentOpsService, Depends(get_agentops_service)],
) -> TraceCreateResponse:
    """Validate and append a TraceRecord to JSONL and Postgres traces_index."""
    return service.record_trace(record)


@router.get("/runs/{run_id}/trace", response_model=RunTraceResponse)
def get_run_trace(
    run_id: str,
    service: Annotated[AgentOpsService, Depends(get_agentops_service)],
) -> RunTraceResponse:
    """Return all recorded TraceRecords and totals for a run_id."""
    res = service.get_run_trace(run_id)
    if res is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Trace not found")
    return res


@router.get("/budget/{run_id}")
def get_budget(
    run_id: str,
    service: Annotated[AgentOpsService, Depends(get_agentops_service)],
) -> dict[str, Any]:
    """Return spent vs cap for tokens, pages, steps, and cost_usd."""
    return service.get_budget(run_id)


@router.get("/registry")
def get_registry(
    service: Annotated[AgentOpsService, Depends(get_agentops_service)],
) -> dict[str, list[dict[str, Any]]]:
    """List versioned prompt and rubric files from prompts/ and rubrics/."""
    return service.list_registry()


@router.post("/events/metric", status_code=status.HTTP_202_ACCEPTED)
def post_metric_event(
    payload: MetricEventPayload,
    service: Annotated[AgentOpsService, Depends(get_agentops_service)],
) -> dict[str, str]:
    """Record approval or blocked injection counter increments."""
    service.record_event_counter(
        approvals=payload.approvals,
        blocked_injections=payload.blocked_injections,
    )
    return {"status": "accepted"}
