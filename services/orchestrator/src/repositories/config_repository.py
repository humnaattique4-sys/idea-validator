"""Configuration repository for M3 Orchestrator and run budgets."""

from __future__ import annotations

import os
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

from shared.schemas import BudgetConfig, ValidateStep


class ServiceMetaConfig(BaseModel):
    """Service identity metadata."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    version: str = Field(min_length=1)


class WorkflowPolicyConfig(BaseModel):
    """Workflow gates, U5 clarifying caps, and candidate duplicate thresholds."""

    model_config = ConfigDict(extra="forbid")

    max_clarifying_questions: int = Field(ge=0, le=5)
    hours_per_week_is_per_person: bool = True
    min_sources: int = Field(ge=1)
    min_platforms: int = Field(ge=1)
    duplicate_name_threshold: float = Field(ge=0.0, le=1.0)
    duplicate_similarity_threshold: float = Field(ge=0.0, le=1.0)


class StepExecutionPolicy(BaseModel):
    """Timeout, retry cap, and estimated cost/token/step budget per workflow stage."""

    model_config = ConfigDict(extra="forbid")

    timeout_s: float = Field(gt=0.0)
    max_retries: int = Field(ge=0, le=5)
    estimated_cost_usd: float = Field(ge=0.0)
    estimated_steps: int = Field(ge=0)
    estimated_tokens: int = Field(ge=0)


class StepsPolicyConfig(BaseModel):
    """Per-step execution configuration covering every Validate state machine step."""

    model_config = ConfigDict(extra="forbid")

    intake: StepExecutionPolicy
    evidence: StepExecutionPolicy
    scorers: StepExecutionPolicy
    features: StepExecutionPolicy
    verdict: StepExecutionPolicy
    challenge: StepExecutionPolicy
    stability: StepExecutionPolicy

    def for_step(self, step: ValidateStep) -> StepExecutionPolicy:
        """Return policy for the given ValidateStep."""
        if step == ValidateStep.CARD:
            return StepExecutionPolicy(
                timeout_s=5.0,
                max_retries=0,
                estimated_cost_usd=0.0,
                estimated_steps=1,
                estimated_tokens=0,
            )
        policy: StepExecutionPolicy = getattr(self, step.value)
        return policy


class ClientEndpointConfig(BaseModel):
    """Downstream HTTP endpoint defaults."""

    model_config = ConfigDict(extra="forbid")

    default_url: str
    timeout_s: float = Field(gt=0.0)
    top_k: int | None = Field(default=None, ge=1, le=50)


class OrchestratorClientsConfig(BaseModel):
    """Downstream service endpoint defaults (M6, M7, M9, M11, M12, M13)."""

    model_config = ConfigDict(extra="forbid")

    m6: ClientEndpointConfig
    m7: ClientEndpointConfig
    m9: ClientEndpointConfig
    m11: ClientEndpointConfig
    m12: ClientEndpointConfig
    m13: ClientEndpointConfig


class OrchestratorConfig(BaseModel):
    """Complete validated ConfigMap schema for M3 Orchestrator."""

    model_config = ConfigDict(extra="forbid")

    service: ServiceMetaConfig
    workflow: WorkflowPolicyConfig
    steps: StepsPolicyConfig
    clients: OrchestratorClientsConfig

    @property
    def m6_url(self) -> str:
        return os.getenv("M6_URL") or self.clients.m6.default_url

    @property
    def m7_url(self) -> str:
        return os.getenv("M7_URL") or self.clients.m7.default_url

    @property
    def m9_url(self) -> str:
        return os.getenv("M9_URL") or self.clients.m9.default_url

    @property
    def m11_url(self) -> str:
        return os.getenv("M11_URL") or self.clients.m11.default_url

    @property
    def m12_url(self) -> str:
        return os.getenv("M12_URL") or self.clients.m12.default_url

    @property
    def m13_url(self) -> str:
        return os.getenv("M13_URL") or self.clients.m13.default_url

    @property
    def use_mocks(self) -> bool:
        return os.getenv("ORCHESTRATOR_USE_MOCKS", "false").strip().lower() in {
            "1",
            "true",
            "yes",
        }


class OrchestratorConfigRepository:
    """Loads and validates config/orchestrator.yaml and config/budgets.yaml."""

    def __init__(
        self,
        orchestrator_config_path: Path | None = None,
        budgets_config_path: Path | None = None,
    ) -> None:
        self._orch_path = orchestrator_config_path or self._resolve_path(
            "ORCHESTRATOR_CONFIG_PATH", "orchestrator.yaml"
        )
        self._budgets_path = budgets_config_path or self._resolve_path(
            "BUDGETS_CONFIG_PATH", "budgets.yaml"
        )
        self._config: OrchestratorConfig | None = None
        self._budget: BudgetConfig | None = None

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

    def load(self) -> tuple[OrchestratorConfig, BudgetConfig]:
        """Load and validate both orchestrator.yaml and budgets.yaml."""
        if not self._orch_path.exists():
            raise FileNotFoundError(f"Orchestrator config file not found: {self._orch_path}")
        raw_orch = yaml.safe_load(self._orch_path.read_text(encoding="utf-8"))
        if not isinstance(raw_orch, dict):
            raise ValueError(f"Orchestrator config must be a YAML mapping: {self._orch_path}")
        self._config = OrchestratorConfig.model_validate(raw_orch)

        if not self._budgets_path.exists():
            raise FileNotFoundError(f"Budgets config file not found: {self._budgets_path}")
        raw_budget = yaml.safe_load(self._budgets_path.read_text(encoding="utf-8"))
        if not isinstance(raw_budget, dict):
            raise ValueError(f"Budgets config must be a YAML mapping: {self._budgets_path}")
        self._budget = BudgetConfig.model_validate(raw_budget)
        return self._config, self._budget

    def get_config(self) -> OrchestratorConfig:
        if self._config is None:
            self.load()
        assert self._config is not None
        return self._config

    def get_budget_config(self) -> BudgetConfig:
        if self._budget is None:
            self.load()
        assert self._budget is not None
        return self._budget
