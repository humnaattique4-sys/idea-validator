"""FastAPI application entrypoint for M5 Tool Layer."""

from __future__ import annotations

import httpx
from fastapi import FastAPI

from services.tools.src.config import ToolsConfig, load_tools_config
from services.tools.src.repositories import RedisToolsStore, ToolsStoreProtocol
from services.tools.src.routes import health_router, tools_router
from services.tools.src.routes.health import get_fetch_service, get_store
from services.tools.src.services import FetchService


def create_app(
    config: ToolsConfig | None = None,
    *,
    store: ToolsStoreProtocol | None = None,
    http_transport: httpx.AsyncBaseTransport | None = None,
    m13_transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    """Create and configure the M5 Tool Layer FastAPI application."""
    cfg = config or load_tools_config()
    tools_store: ToolsStoreProtocol = store or RedisToolsStore(cfg.redis_url)
    service = FetchService(
        config=cfg,
        store=tools_store,
        http_transport=http_transport,
        m13_transport=m13_transport,
    )

    application = FastAPI(
        title="M5 Tool Layer",
        description="Single controlled internet exit: allow-list, rate limits, robots.txt, cache, budget, sanitiser.",
        version="1.0.0",
    )
    application.dependency_overrides[get_store] = lambda: tools_store
    application.dependency_overrides[get_fetch_service] = lambda: service
    application.include_router(health_router)
    application.include_router(tools_router)
    return application


app = create_app()
