"""FastAPI entrypoint for M1 API Gateway."""

from __future__ import annotations

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from services.gateway.src.config import GatewayConfig, get_gateway_config
from services.gateway.src.rate_limit import RateLimiter
from services.gateway.src.routes import GatewayMetrics, build_gateway_router


def create_app(
    config: GatewayConfig | None = None,
    *,
    limiter: RateLimiter | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> FastAPI:
    """Create and configure M1 API Gateway FastAPI app."""
    cfg = config or get_gateway_config()
    rate_limiter = limiter or RateLimiter(cfg.redis_url, limit_per_min=cfg.rate_limit_per_min)
    client = http_client or httpx.AsyncClient(timeout=120.0)
    metrics = GatewayMetrics()

    application = FastAPI(
        title="M1 API Gateway",
        description="Auth, rate limiting, and SSE/REST proxy for Idea Validator.",
        version="1.0.0",
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.include_router(build_gateway_router(cfg, rate_limiter, metrics, client))
    return application


app = create_app()
