"""HTTP and SSE endpoints for M3 Orchestrator Validate workflow and Discover stub."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import JSONResponse, StreamingResponse

from services.orchestrator.src.clients import (
    DiscoverWorkflow,
    HttpM6Client,
    HttpM7Client,
    HttpM9Client,
    HttpM11Client,
    HttpM12Client,
    HttpM13Client,
    M6Client,
    M7Client,
    M9Client,
    M11Client,
    M12Client,
    M13Client,
    MockM6Client,
    MockM7Client,
    MockM9Client,
    MockM11Client,
    MockM12Client,
    MockM13Client,
    StubDiscoverWorkflow,
)
from services.orchestrator.src.repositories import (
    MetricsRepository,
    OrchestratorConfigRepository,
    RunRepository,
)
from services.orchestrator.src.routes.health import (
    get_config_repository,
    get_metrics_repository,
    get_run_repository,
)
from services.orchestrator.src.services import (
    InputRejectedError,
    InvalidRunStateError,
    RunNotFoundError,
    ValidateOrchestrator,
)
from shared.schemas import (
    AnswerRequest,
    ApprovalDecisionRequest,
    ChallengeRunRequest,
    DiscoverRequest,
    DiscoverStubResponse,
    RunSnapshot,
    ValidateRequest,
    WhatIfRunRequest,
)

router = APIRouter(tags=["orchestrator"])


def get_m6_client(
    repo: Annotated[OrchestratorConfigRepository, Depends(get_config_repository)],
) -> M6Client:
    cfg = repo.get_config()
    if cfg.use_mocks:
        return MockM6Client()
    return HttpM6Client(cfg.m6_url, default_timeout_s=cfg.clients.m6.timeout_s)


def get_m7_client(
    repo: Annotated[OrchestratorConfigRepository, Depends(get_config_repository)],
) -> M7Client:
    cfg = repo.get_config()
    if cfg.use_mocks:
        return MockM7Client()
    return HttpM7Client(cfg.m7_url, default_timeout_s=cfg.clients.m7.timeout_s)


def get_m9_client(
    repo: Annotated[OrchestratorConfigRepository, Depends(get_config_repository)],
) -> M9Client:
    cfg = repo.get_config()
    if cfg.use_mocks:
        return MockM9Client()
    return HttpM9Client(cfg.m9_url, default_timeout_s=cfg.clients.m9.timeout_s)


def get_m11_client(
    repo: Annotated[OrchestratorConfigRepository, Depends(get_config_repository)],
) -> M11Client:
    cfg = repo.get_config()
    if cfg.use_mocks:
        return MockM11Client()
    return HttpM11Client(cfg.m11_url, default_timeout_s=cfg.clients.m11.timeout_s)


def get_m12_client(
    repo: Annotated[OrchestratorConfigRepository, Depends(get_config_repository)],
) -> M12Client:
    cfg = repo.get_config()
    if cfg.use_mocks:
        return MockM12Client(budget=repo.get_budget_config())
    return HttpM12Client(cfg.m12_url, default_timeout_s=cfg.clients.m12.timeout_s)


def get_m13_client(
    repo: Annotated[OrchestratorConfigRepository, Depends(get_config_repository)],
) -> M13Client:
    cfg = repo.get_config()
    if cfg.use_mocks:
        return MockM13Client()
    return HttpM13Client(cfg.m13_url, default_timeout_s=cfg.clients.m13.timeout_s)


def get_discover_workflow() -> DiscoverWorkflow:
    return StubDiscoverWorkflow()


def get_validate_orchestrator(
    repo: Annotated[OrchestratorConfigRepository, Depends(get_config_repository)],
    runs: Annotated[RunRepository, Depends(get_run_repository)],
    metrics: Annotated[MetricsRepository, Depends(get_metrics_repository)],
    m6: Annotated[M6Client, Depends(get_m6_client)],
    m7: Annotated[M7Client, Depends(get_m7_client)],
    m9: Annotated[M9Client, Depends(get_m9_client)],
    m11: Annotated[M11Client, Depends(get_m11_client)],
    m12: Annotated[M12Client, Depends(get_m12_client)],
    m13: Annotated[M13Client, Depends(get_m13_client)],
) -> ValidateOrchestrator:
    return ValidateOrchestrator(
        config=repo.get_config(),
        budget=repo.get_budget_config(),
        runs=runs,
        metrics=metrics,
        m6=m6,
        m7=m7,
        m9=m9,
        m11=m11,
        m12=m12,
        m13=m13,
    )


@router.post("/validate", response_model=RunSnapshot)
async def start_validate(
    payload: ValidateRequest,
    orchestrator: Annotated[ValidateOrchestrator, Depends(get_validate_orchestrator)],
) -> RunSnapshot:
    """Execute or pause the Validate workflow and return run snapshot with run_id."""
    try:
        return await orchestrator.start_validate(payload)
    except InvalidRunStateError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post(
    "/discover",
    response_model=DiscoverStubResponse,
    status_code=status.HTTP_501_NOT_IMPLEMENTED,
)
async def start_discover(
    payload: DiscoverRequest,
    workflow: Annotated[DiscoverWorkflow, Depends(get_discover_workflow)],
) -> JSONResponse:
    """Discover stub behind DiscoverWorkflow interface until M8 is implemented."""
    stub = await workflow.discover(payload)
    return JSONResponse(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        content=stub.model_dump(mode="json"),
    )


@router.get("/runs/{run_id}", response_model=RunSnapshot)
def get_run(
    run_id: str,
    runs: Annotated[RunRepository, Depends(get_run_repository)],
) -> RunSnapshot:
    """Fetch current run snapshot, status, versions, and spend by run_id."""
    snap = runs.get_snapshot(run_id)
    if snap is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"Run '{run_id}' not found"
        )
    return snap


@router.get("/runs/{run_id}/events")
async def stream_run_events(
    run_id: str,
    runs: Annotated[RunRepository, Depends(get_run_repository)],
    follow: Annotated[bool, Query()] = False,
) -> StreamingResponse:
    """Stream progress events (agent, tool calls, spend) as Server-Sent Events (SSE)."""
    if runs.get(run_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"Run '{run_id}' not found"
        )

    async def _sse_generator() -> AsyncIterator[str]:
        async for event in runs.stream_events(run_id, follow=follow):
            yield (
                f"id: {event.event_id}\n"
                f"event: {event.event_type}\n"
                f"data: {event.model_dump_json()}\n\n"
            )

    return StreamingResponse(_sse_generator(), media_type="text/event-stream")


@router.post("/runs/{run_id}/answer", response_model=RunSnapshot)
async def answer_run(
    run_id: str,
    payload: AnswerRequest,
    orchestrator: Annotated[ValidateOrchestrator, Depends(get_validate_orchestrator)],
) -> RunSnapshot:
    """Provide clarifying answers for U5 and resume the Validate workflow."""
    try:
        return await orchestrator.submit_answer(run_id, payload)
    except RunNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InvalidRunStateError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except InputRejectedError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
        ) from exc


@router.post("/runs/{run_id}/approve", response_model=RunSnapshot)
async def approve_run(
    run_id: str,
    payload: ApprovalDecisionRequest,
    orchestrator: Annotated[ValidateOrchestrator, Depends(get_validate_orchestrator)],
) -> RunSnapshot:
    """Approve or decline a paused U4 costly step and resume or stop cleanly."""
    try:
        return await orchestrator.submit_approval(run_id, payload)
    except RunNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InvalidRunStateError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/runs/{run_id}/challenge", response_model=RunSnapshot)
async def challenge_run(
    run_id: str,
    payload: ChallengeRunRequest,
    orchestrator: Annotated[ValidateOrchestrator, Depends(get_validate_orchestrator)],
) -> RunSnapshot:
    """U8: verify objections through M12 and recompute verdict with accepted objections."""
    try:
        return await orchestrator.submit_challenge(run_id, payload)
    except RunNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InvalidRunStateError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/runs/{run_id}/whatif", response_model=RunSnapshot)
async def whatif_run(
    run_id: str,
    payload: WhatIfRunRequest,
    orchestrator: Annotated[ValidateOrchestrator, Depends(get_validate_orchestrator)],
) -> RunSnapshot:
    """U7: re-run only steps whose inputs changed and produce next verdict version via M11."""
    try:
        return await orchestrator.submit_whatif(run_id, payload)
    except RunNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InvalidRunStateError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
