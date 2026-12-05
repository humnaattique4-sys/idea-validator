"""Configuration repository for M7 Niche and Trend Analyst."""

from __future__ import annotations

import os
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field


class ServiceMetaConfig(BaseModel):
    """Service identity metadata."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    version: str = Field(min_length=1)


class ClusteringConfig(BaseModel):
    """TF-IDF clustering settings."""

    model_config = ConfigDict(extra="forbid")

    similarity_threshold: float = Field(ge=0.0, le=1.0)
    max_name_terms: int = Field(ge=1, le=6)
    tag_weight: float = Field(ge=1.0, le=10.0)


class ClassificationConfig(BaseModel):
    """Rising / saturated / flat classification rules."""

    model_config = ConfigDict(extra="forbid")

    rising_min_size: int = Field(ge=1)
    rising_min_slope: float
    saturated_min_size: int = Field(ge=1)
    saturated_max_slope: float
    launch_sources: list[str] = Field(default_factory=lambda: ["producthunt"])


class GapsConfig(BaseModel):
    """Gap detection bounds."""

    model_config = ConfigDict(extra="forbid")

    min_demand_mentions: int = Field(ge=1)
    min_complaint_cards: int = Field(ge=0)
    max_launched_competitors: int = Field(ge=0)
    max_complaint_themes: int = Field(ge=1, le=10)


class TrendMatchConfig(BaseModel):
    """Threshold for matching an idea to analyzed niches in /trend-growth."""

    model_config = ConfigDict(extra="forbid")

    min_similarity: float = Field(ge=0.0, le=1.0)


class DownstreamClientConfig(BaseModel):
    """HTTP client timeout and retry configuration."""

    model_config = ConfigDict(extra="forbid")

    default_url: str
    timeout_s: float = Field(gt=0.0)
    max_retries: int = Field(ge=0, le=5)


class AnalystClientsConfig(BaseModel):
    """M6 and M13 downstream client configurations."""

    model_config = ConfigDict(extra="forbid")

    m6: DownstreamClientConfig
    m13: DownstreamClientConfig


class AnalystConfig(BaseModel):
    """Complete validated ConfigMap schema for M7 Analyst."""

    model_config = ConfigDict(extra="forbid")

    service: ServiceMetaConfig
    clustering: ClusteringConfig
    classification: ClassificationConfig
    gaps: GapsConfig
    trend_match: TrendMatchConfig
    clients: AnalystClientsConfig

    @property
    def m6_url(self) -> str:
        return os.getenv("M6_URL") or self.clients.m6.default_url

    @property
    def m13_url(self) -> str:
        return os.getenv("M13_URL") or self.clients.m13.default_url

    @property
    def use_mocks(self) -> bool:
        return os.getenv("ANALYST_USE_MOCKS", "false").strip().lower() in {
            "1",
            "true",
            "yes",
        }


class AnalystConfigRepository:
    """Loads and validates config/analyst.yaml from disk."""

    def __init__(self, config_path: Path | None = None) -> None:
        self._config_path = config_path or self._resolve_default_path()
        self._config: AnalystConfig | None = None

    @staticmethod
    def _resolve_default_path() -> Path:
        env_path = os.getenv("ANALYST_CONFIG_PATH")
        if env_path:
            return Path(env_path)
        config_dir = os.getenv("CONFIG_DIR")
        if config_dir:
            return Path(config_dir) / "analyst.yaml"
        repo_default = Path(__file__).resolve().parents[4] / "config" / "analyst.yaml"
        if repo_default.exists():
            return repo_default
        return Path("/app/config/analyst.yaml")

    @property
    def config_path(self) -> Path:
        return self._config_path

    def load(self) -> AnalystConfig:
        if not self._config_path.exists():
            raise FileNotFoundError(f"Analyst config file not found: {self._config_path}")
        raw = yaml.safe_load(self._config_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError(f"Analyst config must be a YAML mapping: {self._config_path}")
        self._config = AnalystConfig.model_validate(raw)
        return self._config

    def get_config(self) -> AnalystConfig:
        if self._config is None:
            return self.load()
        return self._config
