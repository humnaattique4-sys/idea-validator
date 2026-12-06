"""Configuration for M1 API Gateway."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class GatewayConfig:
    """Upstream service URLs and security/rate-limit settings."""

    m2_url: str
    m3_url: str
    m6_url: str
    m7_url: str
    m8_url: str
    m11_url: str
    m12_url: str
    m13_url: str
    redis_url: str
    jwt_secret: str
    jwt_ttl_seconds: int
    rate_limit_per_min: int
    cors_origins: list[str]


def get_gateway_config() -> GatewayConfig:
    """Load GatewayConfig from environment variables."""
    raw_origins = os.getenv(
        "CORS_ORIGINS", "http://localhost:3000,http://localhost:8080,http://localhost:5173"
    )
    return GatewayConfig(
        m2_url=os.getenv("M2_URL", "http://profile:8000").rstrip("/"),
        m3_url=os.getenv("M3_URL", "http://orchestrator:8000").rstrip("/"),
        m6_url=os.getenv("M6_URL", "http://kb:8000").rstrip("/"),
        m7_url=os.getenv("M7_URL", "http://analyst:8000").rstrip("/"),
        m8_url=os.getenv("M8_URL", "http://ideation:8000").rstrip("/"),
        m11_url=os.getenv("M11_URL", "http://verdict:8000").rstrip("/"),
        m12_url=os.getenv("M12_URL", "http://critic:8000").rstrip("/"),
        m13_url=os.getenv("M13_URL", "http://agentops:8000").rstrip("/"),
        redis_url=os.getenv("REDIS_URL", "redis://redis:6379/0"),
        jwt_secret=os.getenv("JWT_SECRET", "dev-only-change-in-prod"),
        jwt_ttl_seconds=int(os.getenv("JWT_TTL_SECONDS", "86400")),
        rate_limit_per_min=int(os.getenv("GATEWAY_RATE_LIMIT_PER_MIN", "120")),
        cors_origins=[o.strip() for o in raw_origins.split(",") if o.strip()],
    )
