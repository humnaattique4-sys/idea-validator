"""Verdict computation and what-if routes for M11 Verdict Engine."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from services.verdict.src.repositories import ConfigRepository
from services.verdict.src.routes.health import get_config_repository
from services.verdict.src.services import VerdictEngine
from shared.schemas import Verdict, VerdictRequest, WhatIfRequest

router = APIRouter(tags=["verdict"])


def get_verdict_engine() -> VerdictEngine:
    """Provide stateless VerdictEngine instance."""
    return VerdictEngine()


@router.post("/verdict", response_model=Verdict)
def compute_verdict(
    payload: VerdictRequest,
    repo: Annotated[ConfigRepository, Depends(get_config_repository)],
    engine: Annotated[VerdictEngine, Depends(get_verdict_engine)],
) -> Verdict:
    """Compute a deterministic GO / PIVOT / NO-GO / INSUFFICIENT_EVIDENCE verdict."""
    config = repo.get_config()
    return engine.evaluate(payload, config)


@router.post("/whatif", response_model=Verdict)
def compute_whatif(
    payload: WhatIfRequest,
    repo: Annotated[ConfigRepository, Depends(get_config_repository)],
    engine: Annotated[VerdictEngine, Depends(get_verdict_engine)],
) -> Verdict:
    """Evaluate explicit overrides/deltas or apply the minimal GO change."""
    config = repo.get_config()
    return engine.evaluate_whatif(payload, config)
