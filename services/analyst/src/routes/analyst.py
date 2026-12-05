"""HTTP routes for M7 Niche and Trend Analyst."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from services.analyst.src.clients import (
    HttpM6Client,
    HttpM13Client,
    M6Client,
    M13Client,
    MockM6Client,
    MockM13Client,
)
from services.analyst.src.repositories import (
    AnalystConfigRepository,
    AnalystStateRepository,
    MetricsRepository,
)
from services.analyst.src.routes.health import (
    get_config_repository,
    get_metrics_repository,
    get_state_repository,
)
from services.analyst.src.services import AnalystService
from shared.schemas import (
    AnalyzeRequest,
    AnalyzeResponse,
    GapsListResponse,
    NichesListResponse,
    TrendGrowthRequest,
    TrendGrowthResponse,
)

router = APIRouter(tags=["analyst"])


def get_m6_client(
    repo: Annotated[AnalystConfigRepository, Depends(get_config_repository)],
) -> M6Client:
    cfg = repo.get_config()
    if cfg.use_mocks:
        return MockM6Client()
    return HttpM6Client(cfg.m6_url, default_timeout_s=cfg.clients.m6.timeout_s)


def get_m13_client(
    repo: Annotated[AnalystConfigRepository, Depends(get_config_repository)],
) -> M13Client:
    cfg = repo.get_config()
    if cfg.use_mocks:
        return MockM13Client()
    return HttpM13Client(cfg.m13_url, default_timeout_s=cfg.clients.m13.timeout_s)


def get_analyst_service(
    repo: Annotated[AnalystConfigRepository, Depends(get_config_repository)],
    state: Annotated[AnalystStateRepository, Depends(get_state_repository)],
    metrics: Annotated[MetricsRepository, Depends(get_metrics_repository)],
    m6: Annotated[M6Client, Depends(get_m6_client)],
    m13: Annotated[M13Client, Depends(get_m13_client)],
) -> AnalystService:
    return AnalystService(
        config=repo.get_config(),
        state=state,
        metrics=metrics,
        m6=m6,
        m13=m13,
    )


@router.post("/analyze", response_model=AnalyzeResponse)
async def analyze(
    payload: AnalyzeRequest,
    service: Annotated[AnalystService, Depends(get_analyst_service)],
) -> AnalyzeResponse:
    """Cluster IdeaCards into named niches, monthly stats, classifications, and gaps."""
    return await service.analyze(payload)


@router.get("/niches", response_model=NichesListResponse)
def list_niches(
    service: Annotated[AnalystService, Depends(get_analyst_service)],
) -> NichesListResponse:
    """Return latest analyzed niches (empty list with null last_analyzed_at before first run)."""
    return service.get_niches()


@router.get("/gaps", response_model=GapsListResponse)
def list_gaps(
    service: Annotated[AnalystService, Depends(get_analyst_service)],
) -> GapsListResponse:
    """Return latest analyzed gaps (empty list with null last_analyzed_at before first run)."""
    return service.get_gaps()


@router.post("/trend-growth", response_model=TrendGrowthResponse)
async def trend_growth(
    payload: TrendGrowthRequest,
    service: Annotated[AnalystService, Depends(get_analyst_service)],
) -> TrendGrowthResponse:
    """Lookup trend_growth for an idea, tags, or niche_id (null if unmatched)."""
    return await service.get_trend_growth(payload)
