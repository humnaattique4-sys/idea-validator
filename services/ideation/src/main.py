"""FastAPI application entrypoint for M8 Idea Generator agents."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from services.ideation.src.repositories import IdeationConfigRepository, MetricsRepository
from services.ideation.src.routes import health_router, ideation_router
from services.ideation.src.routes.health import (
    get_config_repository,
    get_metrics_repository,
)


def create_app(
    ideation_config_path: Path | None = None,
    budgets_config_path: Path | None = None,
    prompts_dir: Path | None = None,
) -> FastAPI:
    """Create and configure the M8 Idea Generator FastAPI application."""
    repo = IdeationConfigRepository(
        ideation_config_path=ideation_config_path,
        budgets_config_path=budgets_config_path,
        prompts_dir=prompts_dir,
    )
    metrics_store = MetricsRepository()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        repo.load()
        yield

    application = FastAPI(
        title="M8 Idea Generator Agents",
        description="Ideator, Gap Analyst, and Skeptic bounded debate service.",
        version="1.0.0",
        lifespan=lifespan,
    )
    application.dependency_overrides[get_config_repository] = lambda: repo
    application.dependency_overrides[get_metrics_repository] = lambda: metrics_store
    application.include_router(health_router)
    application.include_router(ideation_router)
    return application


app = create_app()
