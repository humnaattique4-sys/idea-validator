"""FastAPI application entrypoint for M10 Scoring Model service."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from services.scorer.src.repositories import MetricsRepository, ScorerConfigRepository
from services.scorer.src.routes import health_router, scorer_router
from services.scorer.src.routes.health import get_config_repository, get_metrics_repository


def create_app(config_path: Path | None = None) -> FastAPI:
    """Create and configure the M10 Scoring Model FastAPI application."""
    repo = ScorerConfigRepository(config_path=config_path)
    metrics_store = MetricsRepository()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        repo.load()
        yield

    application = FastAPI(
        title="M10 Scoring Model Service",
        description="Fine-tuned rubric scorer with schema validation, retry, and hosted fallback.",
        version="1.0.0",
        lifespan=lifespan,
    )
    application.dependency_overrides[get_config_repository] = lambda: repo
    application.dependency_overrides[get_metrics_repository] = lambda: metrics_store
    application.include_router(health_router)
    application.include_router(scorer_router)
    return application


app = create_app()
