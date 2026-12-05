"""Configuration repository for M10 Scoring Model service."""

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


class ScorerModelConfig(BaseModel):
    """Fine-tuned local model path and retry settings (no weights committed)."""

    model_config = ConfigDict(extra="forbid")

    backend: str = Field(min_length=1)
    model_path: str = Field(min_length=1)
    base_model_name: str = Field(min_length=1)
    model_name: str = Field(min_length=1)
    max_new_tokens: int = Field(ge=32, le=2048)
    temperature: float = Field(ge=0.0, le=2.0)
    max_retries: int = Field(ge=0, le=5)
    timeout_s: float = Field(gt=0.0)

    @property
    def resolved_model_path(self) -> str:
        return os.getenv("SCORER_MODEL_PATH") or self.model_path


class ScorerFallbackConfig(BaseModel):
    """Hosted model fallback configuration."""

    model_config = ConfigDict(extra="forbid")

    default_url: str
    model_name: str = Field(min_length=1)
    timeout_s: float = Field(gt=0.0)
    max_retries: int = Field(ge=0, le=3)

    @property
    def resolved_url(self) -> str:
        return os.getenv("HOSTED_MODEL_URL") or self.default_url


class ScorerGuardrailsConfig(BaseModel):
    """Sanitization and evidence grounding settings."""

    model_config = ConfigDict(extra="forbid")

    strip_instruction_like_text: bool = True
    delimit_untrusted_data: bool = True
    require_valid_evidence_ids: bool = True


class ScorerConfig(BaseModel):
    """Validated ConfigMap schema for M10 Scoring Model service."""

    model_config = ConfigDict(extra="forbid")

    service: ServiceMetaConfig
    model: ScorerModelConfig
    fallback: ScorerFallbackConfig
    guardrails: ScorerGuardrailsConfig

    @property
    def use_mocks(self) -> bool:
        return os.getenv("SCORER_USE_MOCKS", "false").strip().lower() in {
            "1",
            "true",
            "yes",
        }


class ScorerConfigRepository:
    """Loads and validates config/scorer.yaml from ConfigMap mounts."""

    def __init__(self, config_path: Path | None = None) -> None:
        self._config_path = config_path or self._resolve_default_path()
        self._config: ScorerConfig | None = None

    @staticmethod
    def _resolve_default_path() -> Path:
        explicit = os.getenv("SCORER_CONFIG_PATH")
        if explicit:
            return Path(explicit)
        config_dir = os.getenv("CONFIG_DIR")
        if config_dir:
            return Path(config_dir) / "scorer.yaml"
        repo_default = Path(__file__).resolve().parents[4] / "config" / "scorer.yaml"
        if repo_default.exists():
            return repo_default
        return Path("/app/config/scorer.yaml")

    def load(self) -> ScorerConfig:
        if not self._config_path.exists():
            raise FileNotFoundError(f"Scorer config file not found: {self._config_path}")
        raw = yaml.safe_load(self._config_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError(f"Scorer config must be a YAML mapping: {self._config_path}")
        self._config = ScorerConfig.model_validate(raw)
        return self._config

    def get_config(self) -> ScorerConfig:
        if self._config is None:
            self.load()
        assert self._config is not None
        return self._config
