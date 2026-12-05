"""Configuration repository for M12 Critic & Guardrails and run budgets."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from shared.schemas import BudgetConfig


class ServiceMetaConfig(BaseModel):
    """Service identity metadata."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    version: str = Field(min_length=1)


class ClaimCheckSettings(BaseModel):
    """Deterministic claim check and optional judge toggles."""

    model_config = ConfigDict(extra="forbid")

    min_quote_overlap: float = Field(ge=0.0, le=1.0)
    enable_optional_judge: bool = True


class InputRailSettings(BaseModel):
    """User-input guardrail bounds and injection policy."""

    model_config = ConfigDict(extra="forbid")

    min_chars: int = Field(ge=1)
    max_idea_chars: int = Field(ge=10)
    max_answer_chars: int = Field(ge=10)
    injection_action: Literal["reject", "sanitize"] = "reject"


class GuardrailsSettings(BaseModel):
    """Evidence sanitization flags."""

    model_config = ConfigDict(extra="forbid")

    strip_instruction_like_text: bool = True
    delimit_untrusted_data: bool = True


class JudgeClientSettings(BaseModel):
    """Optional critic judge client settings."""

    model_config = ConfigDict(extra="forbid")

    default_url: str = ""
    timeout_s: float = Field(gt=0.0)
    max_retries: int = Field(ge=0, le=5)
    model_name: str = Field(min_length=1)


class M13ClientSettings(BaseModel):
    """AgenticOps trace client settings."""

    model_config = ConfigDict(extra="forbid")

    default_url: str
    timeout_s: float = Field(gt=0.0)
    max_retries: int = Field(ge=0, le=5)


class CriticClientsSettings(BaseModel):
    """Downstream client settings for M12."""

    model_config = ConfigDict(extra="forbid")

    judge: JudgeClientSettings
    m13: M13ClientSettings


class CriticConfig(BaseModel):
    """Complete validated ConfigMap schema for M12 Critic."""

    model_config = ConfigDict(extra="forbid")

    service: ServiceMetaConfig
    claim_check: ClaimCheckSettings
    input_rail: InputRailSettings
    guardrails: GuardrailsSettings
    clients: CriticClientsSettings

    @property
    def judge_url(self) -> str:
        return os.getenv("CRITIC_JUDGE_URL") or self.clients.judge.default_url

    @property
    def m13_url(self) -> str:
        return os.getenv("M13_URL") or self.clients.m13.default_url

    @property
    def use_mocks(self) -> bool:
        return os.getenv("CRITIC_USE_MOCKS", "false").strip().lower() in {
            "1",
            "true",
            "yes",
        }


class CriticConfigRepository:
    """Loads and validates critic.yaml and budgets.yaml from ConfigMap mounts."""

    def __init__(
        self,
        critic_config_path: Path | None = None,
        budgets_config_path: Path | None = None,
    ) -> None:
        self._critic_path = critic_config_path or self._resolve_path(
            "CRITIC_CONFIG_PATH", "critic.yaml"
        )
        self._budgets_path = budgets_config_path or self._resolve_path(
            "BUDGETS_CONFIG_PATH", "budgets.yaml"
        )
        self._critic_config: CriticConfig | None = None
        self._budget_config: BudgetConfig | None = None

    @staticmethod
    def _resolve_path(env_var: str, filename: str) -> Path:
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

    def load(self) -> tuple[CriticConfig, BudgetConfig]:
        """Load and validate both critic.yaml and budgets.yaml."""
        if not self._critic_path.exists():
            raise FileNotFoundError(f"Critic config file not found: {self._critic_path}")
        raw_critic = yaml.safe_load(self._critic_path.read_text(encoding="utf-8"))
        if not isinstance(raw_critic, dict):
            raise ValueError(f"Critic config must be a YAML mapping: {self._critic_path}")
        self._critic_config = CriticConfig.model_validate(raw_critic)

        if not self._budgets_path.exists():
            raise FileNotFoundError(f"Budgets config file not found: {self._budgets_path}")
        raw_budgets = yaml.safe_load(self._budgets_path.read_text(encoding="utf-8"))
        if not isinstance(raw_budgets, dict):
            raise ValueError(f"Budgets config must be a YAML mapping: {self._budgets_path}")
        self._budget_config = BudgetConfig.model_validate(raw_budgets)
        return self._critic_config, self._budget_config

    def get_critic_config(self) -> CriticConfig:
        if self._critic_config is None:
            self.load()
        assert self._critic_config is not None
        return self._critic_config

    def get_budget_config(self) -> BudgetConfig:
        if self._budget_config is None:
            self.load()
        assert self._budget_config is not None
        return self._budget_config
