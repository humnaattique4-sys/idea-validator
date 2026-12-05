"""FastAPI application entrypoint for M2 Profile, Session, and Cache."""

from __future__ import annotations

from fastapi import FastAPI
from sqlalchemy.engine import Engine

from services.profile.src.config import ProfileSettings, get_settings
from services.profile.src.db import build_engine, build_session_factory
from services.profile.src.repositories import (
    CacheProtocol,
    ProfileRepository,
    RedisCacheRepository,
)
from services.profile.src.routes import health_router, profile_router
from services.profile.src.routes.health import get_cache, get_session_factory
from services.profile.src.routes.profile import get_profile_service
from services.profile.src.services import ProfileService


def create_app(
    settings: ProfileSettings | None = None,
    *,
    engine: Engine | None = None,
    cache: CacheProtocol | None = None,
) -> FastAPI:
    """Create and configure the M2 Profile FastAPI application."""
    cfg = settings or get_settings()
    db_engine = engine or build_engine(cfg.database_url)
    session_factory = build_session_factory(db_engine)
    cache_repo: CacheProtocol = cache or RedisCacheRepository(cfg.redis_url)
    service = ProfileService(
        repo=ProfileRepository(),
        cache=cache_repo,
        cache_ttl_seconds=cfg.cache_ttl_seconds,
    )

    application = FastAPI(
        title="M2 Profile, Session and Cache",
        description=(
            "Postgres persistence and versioned Redis caching for profiles, ideas, runs, "
            "and verdicts."
        ),
        version="1.0.0",
    )
    application.dependency_overrides[get_session_factory] = lambda: session_factory
    application.dependency_overrides[get_cache] = lambda: cache_repo
    application.dependency_overrides[get_profile_service] = lambda: service
    application.include_router(health_router)
    application.include_router(profile_router)
    return application


app = create_app()
