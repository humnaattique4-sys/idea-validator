"""FastAPI application entrypoint for M12 Critic and Guardrails."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from services.critic.src.repositories import CriticConfigRepository, MetricsRepository
from services.critic.src.routes import critic_router, health_router
from services.critic.src.routes.health import (
    get_config_repository,
    get_metrics_repository,
)


def create_app(
    critic_config_path: Path | None = None,
    budgets_config_path: Path | None = None,
) -> FastAPI:
    """Create and configure the M12 Critic and Guardrails FastAPI application."""
    repo = CriticConfigRepository(
        critic_config_path=critic_config_path,
        budgets_config_path=budgets_config_path,
    )
    metrics_store = MetricsRepository()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        repo.load()
        yield

    application = FastAPI(
        title="M12 Critic and Guardrails",
        description="Evidence claim verification, injection defense, input rail, and budget gate.",
        version="1.0.0",
        lifespan=lifespan,
    )
    application.dependency_overrides[get_config_repository] = lambda: repo
    application.dependency_overrides[get_metrics_repository] = lambda: metrics_store
    application.include_router(health_router)
    application.include_router(critic_router)
    return application


app = create_app()
