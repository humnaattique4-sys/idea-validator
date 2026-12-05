"""FastAPI application entrypoint for M9 Validation Agents."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from services.validators.src.repositories import ValidatorsConfigRepository
from services.validators.src.routes import health_router, validators_router
from services.validators.src.routes.health import get_config_repository


def create_app(
    config_path: Path | None = None,
    rubrics_dir: Path | None = None,
) -> FastAPI:
    """Create and configure the M9 Validation Agents FastAPI application."""
    repo = ValidatorsConfigRepository(config_path=config_path, rubrics_dir=rubrics_dir)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        repo.load()
        yield

    application = FastAPI(
        title="M9 Validation Agents",
        description="Four parallel rubric-backed validation scorers with evidence grounding.",
        version="1.0.0",
        lifespan=lifespan,
    )
    application.dependency_overrides[get_config_repository] = lambda: repo
    application.include_router(health_router)
    application.include_router(validators_router)
    return application


app = create_app()
