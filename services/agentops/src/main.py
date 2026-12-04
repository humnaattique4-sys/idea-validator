"""FastAPI application entrypoint for M13 AgenticOps."""

from __future__ import annotations

from fastapi import FastAPI
from sqlalchemy.engine import Engine

from services.agentops.src.config import AgentOpsSettings, get_settings
from services.agentops.src.repositories import TraceRepository, build_engine
from services.agentops.src.routes import agentops_router, health_router
from services.agentops.src.routes.health import get_agentops_service, get_trace_repo
from services.agentops.src.services import AgentOpsService


def create_app(
    settings: AgentOpsSettings | None = None,
    *,
    engine: Engine | None = None,
) -> FastAPI:
    """Create and configure the M13 AgenticOps FastAPI application."""
    cfg = settings or get_settings()
    db_engine = engine or build_engine(cfg.database_url)
    repo = TraceRepository(traces_dir=cfg.traces_dir, engine=db_engine)
    service = AgentOpsService(
        repo=repo,
        budgets=cfg.budgets,
        prompts_dir=cfg.prompts_dir,
        rubrics_dir=cfg.rubrics_dir,
    )

    application = FastAPI(
        title="M13 AgenticOps",
        description="Tracing, budgets, prompt/rubric registry, Prometheus metrics, and replay.",
        version="1.0.0",
    )
    application.dependency_overrides[get_trace_repo] = lambda: repo
    application.dependency_overrides[get_agentops_service] = lambda: service
    application.include_router(health_router)
    application.include_router(agentops_router)
    return application


app = create_app()
