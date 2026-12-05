"""POST /score route for M10 Scoring Model service."""

from __future__ import annotations

import os
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from services.scorer.src.clients import (
    HostedFallbackClient,
    HttpHostedFallbackClient,
    LocalModelClient,
    MockHostedFallbackClient,
    MockLocalModelClient,
    TransformersLocalModelClient,
)
from services.scorer.src.repositories import MetricsRepository, ScorerConfigRepository
from services.scorer.src.routes.health import get_config_repository, get_metrics_repository
from services.scorer.src.services import ScorerInferenceError, ScorerService
from shared.schemas import DimensionScore, ScoreRequest

router = APIRouter(tags=["scorer"])


def get_local_model_client(
    repo: Annotated[ScorerConfigRepository, Depends(get_config_repository)],
) -> LocalModelClient:
    cfg = repo.get_config()
    if cfg.use_mocks or cfg.model.backend == "mock":
        return MockLocalModelClient(model_name=cfg.model.model_name)
    return TransformersLocalModelClient(
        model_path=cfg.model.resolved_model_path,
        max_new_tokens=cfg.model.max_new_tokens,
        temperature=cfg.model.temperature,
    )


def get_fallback_client(
    repo: Annotated[ScorerConfigRepository, Depends(get_config_repository)],
) -> HostedFallbackClient | None:
    cfg = repo.get_config()
    if cfg.use_mocks or cfg.model.backend == "mock":
        return MockHostedFallbackClient(model_name=cfg.fallback.model_name)
    fb_url = cfg.fallback.resolved_url
    if fb_url:
        return HttpHostedFallbackClient(
            base_url=fb_url,
            default_timeout_s=cfg.fallback.timeout_s,
            api_key=os.getenv("HOSTED_MODEL_API_KEY") or None,
        )
    return None


def get_scorer_service(
    repo: Annotated[ScorerConfigRepository, Depends(get_config_repository)],
    metrics: Annotated[MetricsRepository, Depends(get_metrics_repository)],
    local_model: Annotated[LocalModelClient, Depends(get_local_model_client)],
    fallback_model: Annotated[HostedFallbackClient | None, Depends(get_fallback_client)],
) -> ScorerService:
    return ScorerService(
        config=repo.get_config(),
        metrics=metrics,
        local_model=local_model,
        fallback_model=fallback_model,
    )


@router.post("/score", response_model=DimensionScore)
async def score_idea(
    payload: ScoreRequest,
    service: Annotated[ScorerService, Depends(get_scorer_service)],
) -> DimensionScore:
    """Score a single dimension from rubric, idea, and evidence (retry once, then fallback)."""
    try:
        return await service.score(payload)
    except ScorerInferenceError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
