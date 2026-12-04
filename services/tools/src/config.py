"""Configuration for M5 Tool Layer."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class DomainRateLimit:
    rate_per_sec: float = 2.0
    burst: int = 5


@dataclass(frozen=True)
class ToolsConfig:
    """Loaded from config/tools.yaml and environment variables."""

    allowlist: tuple[str, ...] = (
        "hn.algolia.com",
        "hacker-news.firebaseio.com",
        "api.github.com",
        "api.producthunt.com",
    )
    rate_limits: dict[str, DomainRateLimit] = field(default_factory=dict)
    default_rate_limit: DomainRateLimit = field(default_factory=DomainRateLimit)
    response_ttl_seconds: int = 1800
    robots_ttl_seconds: int = 86400
    max_retries: int = 3
    base_delay_seconds: float = 0.5
    redis_url: str = "redis://redis:6379/0"
    m13_url: str = "http://agentops:8000"
    contact_email: str = "student@example.edu"
    github_token: str = ""
    producthunt_token: str = ""

    def rate_for_domain(self, domain: str) -> DomainRateLimit:
        return self.rate_limits.get(domain.lower(), self.default_rate_limit)


def load_tools_config(config_path: Path | None = None) -> ToolsConfig:
    """Load ToolsConfig from YAML and env."""
    path = config_path or Path(os.getenv("TOOLS_CONFIG_PATH", "config/tools.yaml"))
    raw: dict[str, Any] = {}
    if path.exists():
        loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            raw = loaded

    allowlist = tuple(str(d).lower().strip() for d in raw.get("allowlist", []) if d) or (
        "hn.algolia.com",
        "hacker-news.firebaseio.com",
        "api.github.com",
        "api.producthunt.com",
    )
    rl_raw = raw.get("rate_limits", {}) or {}
    default_raw = rl_raw.get("default", {}) or {}
    default_rl = DomainRateLimit(
        rate_per_sec=float(default_raw.get("rate_per_sec", 2.0)),
        burst=int(default_raw.get("burst", 5)),
    )
    rate_limits: dict[str, DomainRateLimit] = {}
    for dom, vals in rl_raw.items():
        if dom == "default" or not isinstance(vals, dict):
            continue
        rate_limits[str(dom).lower()] = DomainRateLimit(
            rate_per_sec=float(vals.get("rate_per_sec", default_rl.rate_per_sec)),
            burst=int(vals.get("burst", default_rl.burst)),
        )

    cache_raw = raw.get("cache", {}) or {}
    retries_raw = raw.get("retries", {}) or {}
    return ToolsConfig(
        allowlist=allowlist,
        rate_limits=rate_limits,
        default_rate_limit=default_rl,
        response_ttl_seconds=int(cache_raw.get("response_ttl_seconds", 1800)),
        robots_ttl_seconds=int(cache_raw.get("robots_ttl_seconds", 86400)),
        max_retries=int(retries_raw.get("max_retries", 3)),
        base_delay_seconds=float(retries_raw.get("base_delay_seconds", 0.5)),
        redis_url=os.getenv("REDIS_URL", "redis://redis:6379/0"),
        m13_url=os.getenv("M13_URL", "http://agentops:8000"),
        contact_email=os.getenv("CONTACT_EMAIL", "student@example.edu"),
        github_token=os.getenv("GITHUB_TOKEN", ""),
        producthunt_token=os.getenv("PRODUCTHUNT_TOKEN", ""),
    )
