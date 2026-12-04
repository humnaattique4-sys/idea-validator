"""Validation scoring route for M9 Validation Agents."""

from __future__ import annotations

import os
from typing import Annotated

from fastapi import APIRouter, Depends

from rubrics.loader import RubricLoader
from services.validators.src.clients import (
    HostedModelClient,
    HttpHostedModelClient,
    HttpM6Client,
    HttpM10Client,
    HttpM13Client,
    M6Client,
    M10Client,
    M13Client,
    MockHostedModelClient,
    MockM6Client,
    MockM10Client,
    MockM13Client,
)
from services.validators.src.repositories import ValidatorsConfigRepository
from services.validators.src.routes.health import get_config_repository
from services.validators.src.services import ValidationOrchestrator
from shared.schemas import ValidateScoresRequest, ValidateScoresResponse

router = APIRouter(tags=["validators"])


def build_orchestrator(repo: ValidatorsConfigRepository) -> ValidationOrchestrator:
    """Construct a ValidationOrchestrator from config/env (mocks or HTTP clients)."""
    cfg = repo.get_config()
    loader = RubricLoader(rubrics_dir=repo.rubrics_dir)
    rubrics = ValidationOrchestrator.load_rubrics_for_config(cfg, loader)

    m6: M6Client
    m10: M10Client
    hosted: HostedModelClient
    m13: M13Client

    if cfg.use_mocks:
        m6 = MockM6Client()
        m10 = MockM10Client()
        hosted = MockHostedModelClient(
            model_name=cfg.clients.hosted_model.model_name or "hosted-fallback@v1"
        )
        m13 = MockM13Client()
    else:
        m6 = HttpM6Client(cfg.m6_url, default_timeout_s=cfg.clients.m6.timeout_s)
        m10 = HttpM10Client(cfg.m10_url, default_timeout_s=cfg.clients.m10.timeout_s)
        hosted = HttpHostedModelClient(
            cfg.hosted_model_url,
            default_timeout_s=cfg.clients.hosted_model.timeout_s,
            api_key=os.getenv("HOSTED_MODEL_API_KEY") or None,
        )
        m13 = HttpM13Client(cfg.m13_url, default_timeout_s=cfg.clients.m13.timeout_s)

    return ValidationOrchestrator(
        m6=m6,
        m10=m10,
        hosted=hosted,
        m13=m13,
        rubrics=rubrics,
        config=cfg,
    )


def get_orchestrator(
    repo: Annotated[ValidatorsConfigRepository, Depends(get_config_repository)],
) -> ValidationOrchestrator:
    """Dependency provider overridden in unit tests."""
    return build_orchestrator(repo)


@router.post("/validate-scores", response_model=ValidateScoresResponse)
async def validate_scores(
    payload: ValidateScoresRequest,
    orchestrator: Annotated[ValidationOrchestrator, Depends(get_orchestrator)],
) -> ValidateScoresResponse:
    """Run all 4 validation scorers in parallel and return grounded scores + abstains."""
    return await orchestrator.validate_scores(payload)
