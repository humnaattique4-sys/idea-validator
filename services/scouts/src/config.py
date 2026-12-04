"""Configuration for M4 Scout Agents."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ScoutsConfig:
    """Runtime settings for M4 Scouts."""

    tools_url: str
    database_url: str
    raw_data_dir: Path
    request_timeout_s: float = 20.0
    rate_limit_backoff_s: float = 2.5


def get_scouts_config() -> ScoutsConfig:
    """Load ScoutsConfig from environment variables."""
    return ScoutsConfig(
        tools_url=os.getenv("M5_URL") or os.getenv("TOOLS_URL") or "http://tools:8000",
        database_url=os.getenv("DATABASE_URL", ""),
        raw_data_dir=Path(os.getenv("RAW_DATA_DIR", "data/raw")),
        request_timeout_s=float(os.getenv("SCOUTS_TIMEOUT_S", "20.0")),
        rate_limit_backoff_s=float(os.getenv("SCOUTS_BACKOFF_S", "2.5")),
    )
