"""FastAPI application entrypoint for M3 Orchestrator."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from services.orchestrator.src.repositories import (
    MetricsRepository,
    OrchestratorConfigRepository,
    RunRepository,
)
from services.orchestrator.src.routes import health_router, orchestrator_router
from services.orchestrator.src.routes.health import (
    get_config_repository,
    get_metrics_repository,
    get_run_repository,
)


def create_app(
    orchestrator_config_path: Path | None = None,
    budgets_config_path: Path | None = None,
) -> FastAPI:
    """Create and configure the M3 Orchestrator FastAPI application."""
    repo = OrchestratorConfigRepository(
        orchestrator_config_path=orchestrator_config_path,
        budgets_config_path=budgets_config_path,
    )
    run_store = RunRepository()
    metrics_store = MetricsRepository()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        repo.load()
        yield

    application = FastAPI(
        title="M3 Orchestrator",
        description=(
            "Lean Validate workflow state machine, budget/clarify gates, SSE, and Discover stub."
        ),
        version="1.0.0",
        lifespan=lifespan,
    )
    application.dependency_overrides[get_config_repository] = lambda: repo
    application.dependency_overrides[get_run_repository] = lambda: run_store
    application.dependency_overrides[get_metrics_repository] = lambda: metrics_store
    application.include_router(health_router)
    application.include_router(orchestrator_router)
    return application


app = create_app()
