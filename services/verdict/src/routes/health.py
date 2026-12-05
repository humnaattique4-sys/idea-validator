"""Health and readiness probe routes for M11 Verdict Engine."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from services.verdict.src.repositories import ConfigRepository

router = APIRouter(tags=["probes"])


def get_config_repository() -> ConfigRepository:
    """Dependency placeholder overridden at FastAPI startup."""
    return ConfigRepository()


@router.get("/health")
def health() -> dict[str, str]:
    """Liveness probe: confirms the process is alive."""
    return {"status": "ok", "service": "verdict"}


@router.get("/ready")
def ready(
    repo: Annotated[ConfigRepository, Depends(get_config_repository)],
) -> dict[str, str]:
    """Readiness probe: confirms ConfigMap rules are loaded and valid."""
    if not repo.is_ready():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Verdict engine configuration is missing or invalid",
        )
    cfg = repo.get_config()
    return {
        "status": "ready",
        "service": "verdict",
        "engine_version": cfg.versions.engine,
        "profile_weights_version": cfg.versions.profile_weights,
    }
