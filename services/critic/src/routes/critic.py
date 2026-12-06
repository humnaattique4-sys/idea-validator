"""M12 Critic and Guardrails HTTP routes."""

from __future__ import annotations

import os
from typing import Annotated

from fastapi import APIRouter, Depends

from services.critic.src.clients import (
    CriticJudgeClient,
    HttpCriticJudgeClient,
    HttpM13Client,
    M13Client,
    MockCriticJudgeClient,
    MockM13Client,
)
from services.critic.src.repositories import CriticConfigRepository, MetricsRepository
from services.critic.src.routes.health import (
    get_config_repository,
    get_metrics_repository,
)
from services.critic.src.services import (
    ApprovalGateService,
    CriticService,
    InputRailService,
)
from shared.schemas import (
    ApprovalCheckRequest,
    ApprovalCheckResponse,
    ChallengeCheckRequest,
    ChallengeCheckResponse,
    ClaimCheckRequest,
    ClaimCheckResponse,
    InputRailRequest,
    InputRailResponse,
    U8ChallengeRequest,
    U8ChallengeResponse,
)

router = APIRouter(tags=["critic"])


def get_m13_client(
    repo: Annotated[CriticConfigRepository, Depends(get_config_repository)],
) -> M13Client:
    """Provide M13 client based on config/env mode."""
    cfg = repo.get_critic_config()
    if cfg.use_mocks:
        return MockM13Client()
    return HttpM13Client(cfg.m13_url, default_timeout_s=cfg.clients.m13.timeout_s)


def get_judge_client(
    repo: Annotated[CriticConfigRepository, Depends(get_config_repository)],
) -> CriticJudgeClient | None:
    """Provide optional CriticJudgeClient when enabled and configured."""
    cfg = repo.get_critic_config()
    if not cfg.claim_check.enable_optional_judge:
        return None
    if cfg.use_mocks:
        return MockCriticJudgeClient()
    if cfg.judge_url:
        return HttpCriticJudgeClient(
            cfg.judge_url,
            default_timeout_s=cfg.clients.judge.timeout_s,
            api_key=os.getenv("CRITIC_JUDGE_API_KEY") or os.getenv("HOSTED_MODEL_API_KEY") or None,
        )
    return None


def get_critic_service(
    repo: Annotated[CriticConfigRepository, Depends(get_config_repository)],
    metrics: Annotated[MetricsRepository, Depends(get_metrics_repository)],
    m13: Annotated[M13Client, Depends(get_m13_client)],
    judge: Annotated[CriticJudgeClient | None, Depends(get_judge_client)],
) -> CriticService:
    """Construct CriticService with injected dependencies."""
    return CriticService(
        config=repo.get_critic_config(),
        metrics=metrics,
        m13=m13,
        judge=judge,
    )


def get_input_rail_service(
    repo: Annotated[CriticConfigRepository, Depends(get_config_repository)],
    metrics: Annotated[MetricsRepository, Depends(get_metrics_repository)],
    m13: Annotated[M13Client, Depends(get_m13_client)],
) -> InputRailService:
    """Construct InputRailService with injected dependencies."""
    return InputRailService(
        config=repo.get_critic_config(),
        metrics=metrics,
        m13=m13,
    )


def get_approval_gate_service(
    repo: Annotated[CriticConfigRepository, Depends(get_config_repository)],
    metrics: Annotated[MetricsRepository, Depends(get_metrics_repository)],
    m13: Annotated[M13Client, Depends(get_m13_client)],
) -> ApprovalGateService:
    """Construct ApprovalGateService with injected dependencies."""
    return ApprovalGateService(
        config=repo.get_critic_config(),
        default_budget=repo.get_budget_config(),
        metrics=metrics,
        m13=m13,
    )


@router.post("/check", response_model=ClaimCheckResponse)
async def check_claims(
    payload: ClaimCheckRequest,
    service: Annotated[CriticService, Depends(get_critic_service)],
) -> ClaimCheckResponse:
    """Verify claims against provided evidence items."""
    return await service.check_claims(payload)


@router.post("/challenge", response_model=ChallengeCheckResponse)
async def review_challenges(
    payload: ChallengeCheckRequest,
    service: Annotated[CriticService, Depends(get_critic_service)],
) -> ChallengeCheckResponse:
    """Verify Skeptic objections and emit M11-compatible ChallengeObjections."""
    return await service.review_challenges(payload)


@router.post("/challenge-claim", response_model=U8ChallengeResponse)
async def challenge_claim(
    payload: U8ChallengeRequest,
    service: Annotated[CriticService, Depends(get_critic_service)],
) -> U8ChallengeResponse:
    """Re-check a single claim for U8 Challenge action (defend or remove)."""
    return await service.challenge_single_claim(payload)


@router.post("/input-rail", response_model=InputRailResponse)
async def check_input_rail(
    payload: InputRailRequest,
    service: Annotated[InputRailService, Depends(get_input_rail_service)],
) -> InputRailResponse:
    """Check user idea text or clarifying answers for empty, oversize, or injection input."""
    return await service.check_input(payload)


@router.post("/approval-check", response_model=ApprovalCheckResponse)
async def check_approval(
    payload: ApprovalCheckRequest,
    service: Annotated[ApprovalGateService, Depends(get_approval_gate_service)],
) -> ApprovalCheckResponse:
    """Enforce ConfigMap run budget caps and return allow or require_approval."""
    return await service.check_approval(payload)
