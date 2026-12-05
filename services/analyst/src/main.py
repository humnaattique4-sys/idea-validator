"""FastAPI application entrypoint for M7 Niche and Trend Analyst."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from services.analyst.src.repositories import (
    AnalystConfigRepository,
    AnalystStateRepository,
    MetricsRepository,
)
from services.analyst.src.routes import analyst_router, health_router
from services.analyst.src.routes.health import (
    get_config_repository,
    get_metrics_repository,
    get_state_repository,
)


def create_app(config_path: Path | None = None) -> FastAPI:
    """Create and configure the M7 Niche and Trend Analyst FastAPI application."""
    repo = AnalystConfigRepository(config_path=config_path)
    state_store = AnalystStateRepository()
    metrics_store = MetricsRepository()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        repo.load()
        yield

    application = FastAPI(
        title="M7 Niche and Trend Analyst",
        description="Deterministic card clustering, monthly time series, trend slope, and gaps.",
        version="1.0.0",
        lifespan=lifespan,
    )
    application.dependency_overrides[get_config_repository] = lambda: repo
    application.dependency_overrides[get_state_repository] = lambda: state_store
    application.dependency_overrides[get_metrics_repository] = lambda: metrics_store
    application.include_router(health_router)
    application.include_router(analyst_router)
    return application


app = create_app()
