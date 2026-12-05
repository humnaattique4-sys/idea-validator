"""Configuration models and repository for M9 Validation Agents."""

from __future__ import annotations

import os
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from shared.schemas import ALL_DIMENSIONS, DimensionName


class ServiceMetaConfig(BaseModel):
    """Service identity metadata."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    version: str = Field(min_length=1)


class ExecutionConfig(BaseModel):
    """Concurrency and feature computation settings."""

    model_config = ConfigDict(extra="forbid")

    parallel_scorers: bool = True
    max_concurrency: int = Field(ge=1, le=16)
    hours_per_week_is_per_person: bool = True
    default_estimated_hours: float = Field(gt=0.0)


class M6ClientConfig(BaseModel):
    """Knowledge Base (M6) client settings."""

    model_config = ConfigDict(extra="forbid")

    default_url: str
    timeout_s: float = Field(gt=0.0)
    max_retries: int = Field(ge=0, le=5)
    top_k: int = Field(ge=1, le=50)


class ModelClientConfig(BaseModel):
    """M10 or Hosted fallback model client settings."""

    model_config = ConfigDict(extra="forbid")

    default_url: str = ""
    timeout_s: float = Field(gt=0.0)
    max_retries: int = Field(ge=0, le=5)
    model_name: str | None = None


class M13ClientConfig(BaseModel):
    """AgenticOps trace (M13) client settings."""

    model_config = ConfigDict(extra="forbid")

    default_url: str
    timeout_s: float = Field(gt=0.0)
    max_retries: int = Field(ge=0, le=5)


class ClientsConfig(BaseModel):
    """Downstream client settings."""

    model_config = ConfigDict(extra="forbid")

    m6: M6ClientConfig
    m10: ModelClientConfig
    hosted_model: ModelClientConfig
    m13: M13ClientConfig


class RubricsVersionConfig(BaseModel):
    """Pinned rubric version per dimension."""

    model_config = ConfigDict(extra="forbid")

    versions: dict[DimensionName, int]

    @model_validator(mode="after")
    def validate_all_dimensions_present(self) -> RubricsVersionConfig:
        missing = set(ALL_DIMENSIONS) - set(self.versions.keys())
        if missing:
            raise ValueError(f"Missing rubric versions for: {sorted(d.value for d in missing)}")
        for dim, ver in self.versions.items():
            if ver < 1:
                raise ValueError(f"Rubric version for '{dim.value}' must be >= 1, got {ver}")
        return self


class GuardrailsConfig(BaseModel):
    """Evidence sanitization and grounding controls."""

    model_config = ConfigDict(extra="forbid")

    strip_instruction_like_text: bool = True
    delimit_untrusted_data: bool = True
    require_valid_evidence_ids: bool = True


class ValidatorsConfig(BaseModel):
    """Complete validated ConfigMap schema for M9."""

    model_config = ConfigDict(extra="forbid")

    service: ServiceMetaConfig
    execution: ExecutionConfig
    clients: ClientsConfig
    rubrics: RubricsVersionConfig
    guardrails: GuardrailsConfig

    @property
    def m6_url(self) -> str:
        return os.getenv("M6_URL") or self.clients.m6.default_url

    @property
    def m10_url(self) -> str:
        return os.getenv("M10_URL") or self.clients.m10.default_url

    @property
    def hosted_model_url(self) -> str:
        return os.getenv("HOSTED_MODEL_URL") or self.clients.hosted_model.default_url

    @property
    def m13_url(self) -> str:
        return os.getenv("M13_URL") or self.clients.m13.default_url

    @property
    def use_mocks(self) -> bool:
        return os.getenv("VALIDATORS_USE_MOCKS", "false").strip().lower() in {
            "1",
            "true",
            "yes",
        }


class ValidatorsConfigRepository:
    """Loads and validates M9 configuration from ConfigMap YAML and env vars."""

    def __init__(
        self,
        config_path: Path | None = None,
        rubrics_dir: Path | None = None,
    ) -> None:
        self._config_path = config_path or self._resolve_default_path()
        self._rubrics_dir = rubrics_dir or self._resolve_default_rubrics_dir()
        self._config: ValidatorsConfig | None = None

    @staticmethod
    def _resolve_default_path() -> Path:
        env_path = os.getenv("VALIDATORS_CONFIG_PATH")
        if env_path:
            return Path(env_path)
        config_dir = os.getenv("CONFIG_DIR")
        if config_dir:
            return Path(config_dir) / "validators.yaml"
        repo_default = Path(__file__).resolve().parents[4] / "config" / "validators.yaml"
        if repo_default.exists():
            return repo_default
        return Path("/app/config/validators.yaml")

    @staticmethod
    def _resolve_default_rubrics_dir() -> Path:
        env_dir = os.getenv("RUBRICS_DIR")
        if env_dir:
            return Path(env_dir)
        repo_default = Path(__file__).resolve().parents[4] / "rubrics"
        if repo_default.exists():
            return repo_default
        return Path("/app/rubrics")

    @property
    def config_path(self) -> Path:
        return self._config_path

    @property
    def rubrics_dir(self) -> Path:
        return self._rubrics_dir

    def load(self) -> ValidatorsConfig:
        """Load and validate YAML config from disk."""
        if not self._config_path.exists():
            raise FileNotFoundError(f"Validators config file not found: {self._config_path}")
        raw = yaml.safe_load(self._config_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError(f"Validators config must be a YAML mapping: {self._config_path}")
        self._config = ValidatorsConfig.model_validate(raw)
        return self._config

    def get_config(self) -> ValidatorsConfig:
        """Return cached validated config, loading from disk if needed."""
        if self._config is None:
            return self.load()
        return self._config
