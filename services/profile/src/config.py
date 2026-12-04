"""Configuration for M2 Profile, Session, and Cache service."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class ProfileSettings:
    """Runtime settings loaded from environment variables."""

    database_url: str = os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg://postgres:postgres@postgres:5432/idea_validator",
    )
    redis_url: str = os.getenv("REDIS_URL", "redis://redis:6379/0")
    cache_ttl_seconds: int = int(os.getenv("CACHE_TTL_SECONDS", "3600"))
    service_name: str = "profile"


def get_settings() -> ProfileSettings:
    """Return current settings from environment."""
    return ProfileSettings(
        database_url=os.getenv(
            "DATABASE_URL",
            "postgresql+psycopg://postgres:postgres@postgres:5432/idea_validator",
        ),
        redis_url=os.getenv("REDIS_URL", "redis://redis:6379/0"),
        cache_ttl_seconds=int(os.getenv("CACHE_TTL_SECONDS", "3600")),
    )
