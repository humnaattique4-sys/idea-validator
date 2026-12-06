"""Configuration for M13 AgenticOps service."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class BudgetCaps:
    """Per-run execution caps."""

    max_cost_usd: float = 0.50
    max_steps: int = 40
    max_tokens: int = 40000
    max_pages: int = 30


@dataclass(frozen=True)
class AgentOpsSettings:
    """Runtime settings for M13."""

    database_url: str
    traces_dir: Path
    prompts_dir: Path
    rubrics_dir: Path
    budgets: BudgetCaps


def load_budget_caps() -> BudgetCaps:
    """Load budget caps from YAML ConfigMap if present, overridden by env vars."""
    data: dict[str, Any] = {}
    cfg_path = Path(os.getenv("BUDGETS_CONFIG_PATH", "config/budgets.yaml"))
    if cfg_path.exists():
        loaded = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            data = loaded

    return BudgetCaps(
        max_cost_usd=float(os.getenv("MAX_COST_USD", str(data.get("max_cost_usd", 0.50)))),
        max_steps=int(os.getenv("MAX_STEPS", str(data.get("max_steps", 40)))),
        max_tokens=int(os.getenv("MAX_TOKENS", str(data.get("max_tokens", 40000)))),
        max_pages=int(os.getenv("MAX_PAGES", str(data.get("max_pages", 30)))),
    )


def get_settings() -> AgentOpsSettings:
    """Return AgentOpsSettings from environment and ConfigMap files."""
    return AgentOpsSettings(
        database_url=os.getenv(
            "DATABASE_URL",
            "postgresql+psycopg://postgres:postgres@postgres:5432/idea_validator",
        ),
        traces_dir=Path(os.getenv("TRACES_DIR", "traces")),
        prompts_dir=Path(os.getenv("PROMPTS_DIR", "prompts")),
        rubrics_dir=Path(os.getenv("RUBRICS_DIR", "rubrics")),
        budgets=load_budget_caps(),
    )
