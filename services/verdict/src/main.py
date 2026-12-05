"""FastAPI application entrypoint for M11 Verdict Engine."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from services.verdict.src.repositories import ConfigRepository
from services.verdict.src.routes import health_router, verdict_router
from services.verdict.src.routes.health import get_config_repository


def create_app(config_path: Path | None = None) -> FastAPI:
    """Create and configure the M11 Verdict Engine FastAPI application."""
    repo = ConfigRepository(config_path=config_path)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        repo.load()
        yield

    application = FastAPI(
        title="M11 Verdict Engine",
        description="Deterministic verdict, sensitivity, and what-if engine (no LLM).",
        version="1.0.0",
        lifespan=lifespan,
    )
    application.dependency_overrides[get_config_repository] = lambda: repo
    application.include_router(health_router)
    application.include_router(verdict_router)
    return application


app = create_app()
