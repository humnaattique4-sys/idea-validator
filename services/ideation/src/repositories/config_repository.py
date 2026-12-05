"""Configuration repository for M8 Idea Generator agents."""

from __future__ import annotations

import os
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

from prompts.loader import ALL_IDEATION_AGENTS, PromptAgentName
from shared.schemas import BudgetConfig


class ServiceMetaConfig(BaseModel):
    """Service identity metadata."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    version: str = Field(min_length=1)


class DebateConfig(BaseModel):
    """Debate loop bounds, hours rules, duplicate thresholds, and round estimates."""

    model_config = ConfigDict(extra="forbid")

    max_rounds: int = Field(ge=1, le=10)
    max_ideas_per_round: int = Field(ge=1, le=20)
    hours_per_week_is_per_person: bool = True
    duplicate_name_threshold: float = Field(ge=0.0, le=1.0)
    duplicate_similarity_threshold: float = Field(ge=0.0, le=1.0)
    estimated_tokens_per_round: int = Field(ge=1)
    estimated_cost_per_round_usd: float = Field(ge=0.0)
    estimated_steps_per_round: int = Field(ge=1)


class PromptsVersionConfig(BaseModel):
    """Pinned prompt versions per M8 agent."""

    model_config = ConfigDict(extra="forbid")

    versions: dict[PromptAgentName, int]

    def validate_complete(self) -> None:
        missing = set(ALL_IDEATION_AGENTS) - set(self.versions.keys())
        if missing:
            raise ValueError(f"Missing prompt versions for: {sorted(missing)}")


class GuardrailsConfig(BaseModel):
    """Evidence sanitization toggles."""

    model_config = ConfigDict(extra="forbid")

    strip_instruction_like_text: bool = True
    delimit_untrusted_data: bool = True


class ServiceClientSettings(BaseModel):
    """Settings for downstream M6, M7, M12, M13 clients."""

    model_config = ConfigDict(extra="forbid")

    default_url: str
    timeout_s: float = Field(gt=0.0)
    max_retries: int = Field(ge=0, le=5)


class ModelClientSettings(BaseModel):
    """Settings for primary and fallback ideation model clients."""

    model_config = ConfigDict(extra="forbid")

    default_url: str = ""
    timeout_s: float = Field(gt=0.0)
    max_retries: int = Field(ge=0, le=5)
    model_name: str = Field(min_length=1)


class IdeationClientsConfig(BaseModel):
    """Downstream client settings."""

    model_config = ConfigDict(extra="forbid")

    m6: ServiceClientSettings
    m7: ServiceClientSettings
    m12: ServiceClientSettings
    m13: ServiceClientSettings
    primary_model: ModelClientSettings
    fallback_model: ModelClientSettings


class IdeationConfig(BaseModel):
    """Complete validated ConfigMap schema for M8 Ideation."""

    model_config = ConfigDict(extra="forbid")

    service: ServiceMetaConfig
    debate: DebateConfig
    prompts: PromptsVersionConfig
    guardrails: GuardrailsConfig
    clients: IdeationClientsConfig

    @property
    def m6_url(self) -> str:
        return os.getenv("M6_URL") or self.clients.m6.default_url

    @property
    def m7_url(self) -> str:
        return os.getenv("M7_URL") or self.clients.m7.default_url

    @property
    def m12_url(self) -> str:
        return os.getenv("M12_URL") or self.clients.m12.default_url

    @property
    def m13_url(self) -> str:
        return os.getenv("M13_URL") or self.clients.m13.default_url

    @property
    def primary_model_url(self) -> str:
        return (
            os.getenv("IDEATION_MODEL_URL")
            or os.getenv("HOSTED_MODEL_URL")
            or self.clients.primary_model.default_url
        )

    @property
    def fallback_model_url(self) -> str:
        return (
            os.getenv("IDEATION_FALLBACK_URL")
            or os.getenv("HOSTED_MODEL_URL")
            or self.clients.fallback_model.default_url
        )

    @property
    def use_mocks(self) -> bool:
        return os.getenv("IDEATION_USE_MOCKS", "false").strip().lower() in {
            "1",
            "true",
            "yes",
        }


class IdeationConfigRepository:
    """Loads ideation.yaml, budgets.yaml, and prompts_dir paths."""

    def __init__(
        self,
        ideation_config_path: Path | None = None,
        budgets_config_path: Path | None = None,
        prompts_dir: Path | None = None,
    ) -> None:
        self._ideation_path = ideation_config_path or self._resolve_config(
            "IDEATION_CONFIG_PATH", "ideation.yaml"
        )
        self._budgets_path = budgets_config_path or self._resolve_config(
            "BUDGETS_CONFIG_PATH", "budgets.yaml"
        )
        self._prompts_dir = prompts_dir or self._resolve_prompts_dir()
        self._config: IdeationConfig | None = None
        self._budget: BudgetConfig | None = None

    @staticmethod
    def _resolve_config(env_var: str, filename: str) -> Path:
        explicit = os.getenv(env_var)
        if explicit:
            return Path(explicit)
        config_dir = os.getenv("CONFIG_DIR")
        if config_dir:
            return Path(config_dir) / filename
        repo_default = Path(__file__).resolve().parents[4] / "config" / filename
        if repo_default.exists():
            return repo_default
        return Path("/app/config") / filename

    @staticmethod
    def _resolve_prompts_dir() -> Path:
        env_dir = os.getenv("PROMPTS_DIR")
        if env_dir:
            return Path(env_dir)
        repo_default = Path(__file__).resolve().parents[4] / "prompts"
        if repo_default.exists():
            return repo_default
        return Path("/app/prompts")

    @property
    def prompts_dir(self) -> Path:
        return self._prompts_dir

    def load(self) -> tuple[IdeationConfig, BudgetConfig]:
        if not self._ideation_path.exists():
            raise FileNotFoundError(f"Ideation config file not found: {self._ideation_path}")
        raw_cfg = yaml.safe_load(self._ideation_path.read_text(encoding="utf-8"))
        if not isinstance(raw_cfg, dict):
            raise ValueError(f"Ideation config must be a YAML mapping: {self._ideation_path}")
        cfg = IdeationConfig.model_validate(raw_cfg)
        cfg.prompts.validate_complete()
        self._config = cfg

        if not self._budgets_path.exists():
            raise FileNotFoundError(f"Budgets config file not found: {self._budgets_path}")
        raw_budget = yaml.safe_load(self._budgets_path.read_text(encoding="utf-8"))
        if not isinstance(raw_budget, dict):
            raise ValueError(f"Budgets config must be a YAML mapping: {self._budgets_path}")
        self._budget = BudgetConfig.model_validate(raw_budget)
        return self._config, self._budget

    def get_config(self) -> IdeationConfig:
        if self._config is None:
            self.load()
        assert self._config is not None
        return self._config

    def get_budget_config(self) -> BudgetConfig:
        if self._budget is None:
            self.load()
        assert self._budget is not None
        return self._budget
