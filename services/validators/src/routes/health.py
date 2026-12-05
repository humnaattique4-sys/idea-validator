"""Health and readiness probe routes for M9 Validation Agents."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from rubrics.loader import RubricLoader
from services.validators.src.repositories import ValidatorsConfigRepository
from services.validators.src.services import ValidationOrchestrator

router = APIRouter(tags=["probes"])


def get_config_repository() -> ValidatorsConfigRepository:
    """Dependency placeholder overridden at FastAPI startup."""
    return ValidatorsConfigRepository()


@router.get("/health")
def health() -> dict[str, str]:
    """Liveness probe: confirms the process is alive."""
    return {"status": "ok", "service": "validators"}


@router.get("/ready")
def ready(
    repo: Annotated[ValidatorsConfigRepository, Depends(get_config_repository)],
) -> dict[str, str]:
    """Readiness probe: confirms ConfigMap and all 6 versioned rubrics load cleanly."""
    try:
        cfg = repo.load()
        loader = RubricLoader(rubrics_dir=repo.rubrics_dir)
        rubrics = ValidationOrchestrator.load_rubrics_for_config(cfg, loader)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Validators service not ready: {exc}",
        ) from exc

    return {
        "status": "ready",
        "service": cfg.service.name,
        "version": cfg.service.version,
        "rubrics_loaded": str(len(rubrics)),
        "mode": "mock" if cfg.use_mocks else "http",
    }
