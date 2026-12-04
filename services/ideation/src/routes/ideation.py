"""HTTP routes for M8 Idea Generator agents."""

from __future__ import annotations

import os
from typing import Annotated

from fastapi import APIRouter, Depends

from prompts.loader import PromptLoader
from services.ideation.src.clients import (
    FallbackModelClient,
    HttpIdeationModelClient,
    HttpM6Client,
    HttpM7Client,
    HttpM12Client,
    HttpM13Client,
    IdeationModelClient,
    M6Client,
    M7Client,
    M12Client,
    M13Client,
    MockFallbackModelClient,
    MockIdeationModelClient,
    MockM6Client,
    MockM7Client,
    MockM12Client,
    MockM13Client,
)
from services.ideation.src.repositories import IdeationConfigRepository, MetricsRepository
from services.ideation.src.routes.health import get_config_repository, get_metrics_repository
from services.ideation.src.services import IdeationService
from shared.schemas import GenerateRequest, GenerateResponse

router = APIRouter(tags=["ideation"])


def get_m6_client(
    repo: Annotated[IdeationConfigRepository, Depends(get_config_repository)],
) -> M6Client:
    cfg = repo.get_config()
    if cfg.use_mocks:
        return MockM6Client()
    return HttpM6Client(cfg.m6_url, default_timeout_s=cfg.clients.m6.timeout_s)


def get_m7_client(
    repo: Annotated[IdeationConfigRepository, Depends(get_config_repository)],
) -> M7Client:
    cfg = repo.get_config()
    if cfg.use_mocks:
        return MockM7Client()
    return HttpM7Client(cfg.m7_url, default_timeout_s=cfg.clients.m7.timeout_s)


def get_m12_client(
    repo: Annotated[IdeationConfigRepository, Depends(get_config_repository)],
) -> M12Client:
    cfg = repo.get_config()
    if cfg.use_mocks:
        return MockM12Client(budget=repo.get_budget_config())
    return HttpM12Client(cfg.m12_url, default_timeout_s=cfg.clients.m12.timeout_s)


def get_m13_client(
    repo: Annotated[IdeationConfigRepository, Depends(get_config_repository)],
) -> M13Client:
    cfg = repo.get_config()
    if cfg.use_mocks:
        return MockM13Client()
    return HttpM13Client(cfg.m13_url, default_timeout_s=cfg.clients.m13.timeout_s)


def get_primary_model_client(
    repo: Annotated[IdeationConfigRepository, Depends(get_config_repository)],
) -> IdeationModelClient:
    cfg = repo.get_config()
    if cfg.use_mocks:
        return MockIdeationModelClient()
    return HttpIdeationModelClient(
        cfg.primary_model_url,
        default_timeout_s=cfg.clients.primary_model.timeout_s,
        api_key=os.getenv("IDEATION_MODEL_API_KEY") or os.getenv("HOSTED_MODEL_API_KEY") or None,
        label="PrimaryIdeationModel",
    )


def get_fallback_model_client(
    repo: Annotated[IdeationConfigRepository, Depends(get_config_repository)],
) -> FallbackModelClient | None:
    cfg = repo.get_config()
    if cfg.use_mocks:
        return MockFallbackModelClient()
    if cfg.fallback_model_url:
        return HttpIdeationModelClient(
            cfg.fallback_model_url,
            default_timeout_s=cfg.clients.fallback_model.timeout_s,
            api_key=(
                os.getenv("IDEATION_FALLBACK_API_KEY")
                or os.getenv("HOSTED_MODEL_API_KEY")
                or None
            ),
            label="FallbackIdeationModel",
        )
    return None


def get_ideation_service(
    repo: Annotated[IdeationConfigRepository, Depends(get_config_repository)],
    metrics: Annotated[MetricsRepository, Depends(get_metrics_repository)],
    m6: Annotated[M6Client, Depends(get_m6_client)],
    m7: Annotated[M7Client, Depends(get_m7_client)],
    m12: Annotated[M12Client, Depends(get_m12_client)],
    m13: Annotated[M13Client, Depends(get_m13_client)],
    primary_model: Annotated[IdeationModelClient, Depends(get_primary_model_client)],
    fallback_model: Annotated[FallbackModelClient | None, Depends(get_fallback_model_client)],
) -> IdeationService:
    cfg = repo.get_config()
    budget = repo.get_budget_config()
    prompts = IdeationService.load_prompts_for_config(
        cfg, PromptLoader(prompts_dir=repo.prompts_dir)
    )
    return IdeationService(
        config=cfg,
        budget=budget,
        prompts=prompts,
        metrics=metrics,
        m6=m6,
        m7=m7,
        m12=m12,
        m13=m13,
        primary_model=primary_model,
        fallback_model=fallback_model,
    )


@router.post("/generate", response_model=GenerateResponse)
async def generate_ideas(
    payload: GenerateRequest,
    service: Annotated[IdeationService, Depends(get_ideation_service)],
) -> GenerateResponse:
    """Run Ideator -> Gap Analyst -> Skeptic/Critic debate loop and return surviving ideas."""
    return await service.generate(payload)
