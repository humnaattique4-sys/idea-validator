"""Configuration models and repository for M11 Verdict Engine."""

from __future__ import annotations

import os
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from shared.schemas import ALL_DIMENSIONS, DimensionName, VerdictConfigOverride


class VersionsConfig(BaseModel):
    """Version identifiers stamped on emitted verdicts."""

    model_config = ConfigDict(extra="forbid")

    engine: str = Field(min_length=1)
    profile_weights: str = Field(min_length=1)
    default_rubrics: str = Field(min_length=1)


class ThresholdsConfig(BaseModel):
    """Threshold and floor settings."""

    model_config = ConfigDict(extra="forbid")

    T_go: float = Field(ge=0.0, le=100.0)
    T_no: float = Field(ge=0.0, le=100.0)
    floor: float = Field(ge=0.0, le=5.0)

    @model_validator(mode="after")
    def validate_order(self) -> ThresholdsConfig:
        if self.T_no > self.T_go:
            raise ValueError(f"T_no ({self.T_no}) cannot exceed T_go ({self.T_go})")
        return self


class ConfidenceConfig(BaseModel):
    """Confidence weighting and abstention threshold."""

    model_config = ConfigDict(extra="forbid")

    dimension_weight: float = Field(ge=0.0, le=1.0)
    source_weight: float = Field(ge=0.0, le=1.0)
    source_norm: int = Field(ge=1)
    min_confidence: float = Field(ge=0.0, le=1.0)

    @model_validator(mode="after")
    def validate_sum(self) -> ConfidenceConfig:
        total = self.dimension_weight + self.source_weight
        if abs(total - 1.0) > 1e-6:
            raise ValueError(f"Confidence weights must sum to 1.0, got {total}")
        return self


class EvidenceGateConfig(BaseModel):
    """Evidence sufficiency gate bounds."""

    model_config = ConfigDict(extra="forbid")

    min_sources: int = Field(ge=1)
    min_platforms: int = Field(ge=1)
    require_dimension_evidence_ids: bool = True


class FeasibilityGateConfig(BaseModel):
    """Feasibility gate configuration."""

    model_config = ConfigDict(extra="forbid")

    hours_per_week_is_per_person: bool = True


class DuplicateGateConfig(BaseModel):
    """Duplicate product gate configuration."""

    model_config = ConfigDict(extra="forbid")

    min_differentiation_bypass: float = Field(ge=0.0, le=5.0)


class GatesConfig(BaseModel):
    """Grouped hard gate rules."""

    model_config = ConfigDict(extra="forbid")

    evidence: EvidenceGateConfig
    feasibility: FeasibilityGateConfig
    duplicate: DuplicateGateConfig


class ChallengeConfig(BaseModel):
    """Challenge penalty configuration."""

    model_config = ConfigDict(extra="forbid")

    score_penalty_per_objection: float = Field(ge=0.0, le=5.0)
    max_score_penalty_per_dimension: float = Field(ge=0.0, le=5.0)
    confidence_penalty_per_objection: float = Field(ge=0.0, le=1.0)


class SensitivityConfig(BaseModel):
    """Sensitivity perturbation configuration."""

    model_config = ConfigDict(extra="forbid")

    weight_delta_pct: float = Field(gt=0.0, lt=1.0)
    score_delta: float = Field(gt=0.0, le=5.0)


class WhatIfSearchConfig(BaseModel):
    """Minimal-change search granularity configuration."""

    model_config = ConfigDict(extra="forbid")

    score_step: float = Field(gt=0.0, le=1.0)
    max_suggestions: int = Field(ge=1, le=10)


class VerdictEngineConfig(BaseModel):
    """Complete validated ConfigMap schema for M11."""

    model_config = ConfigDict(extra="forbid")

    versions: VersionsConfig
    weights: dict[str, dict[DimensionName, float]]
    thresholds: ThresholdsConfig
    confidence: ConfidenceConfig
    gates: GatesConfig
    challenge: ChallengeConfig
    sensitivity: SensitivityConfig
    whatif: WhatIfSearchConfig

    @model_validator(mode="after")
    def validate_goal_weights(self) -> VerdictEngineConfig:
        required_goals = {"startup", "portfolio", "course_project"}
        missing_goals = required_goals - set(self.weights.keys())
        if missing_goals:
            raise ValueError(f"Missing goal weight presets: {sorted(missing_goals)}")
        for goal, mapping in self.weights.items():
            missing_dims = set(ALL_DIMENSIONS) - set(mapping.keys())
            if missing_dims:
                raise ValueError(f"Goal '{goal}' missing dimensions: {sorted(missing_dims)}")
            if any(w < 0 for w in mapping.values()):
                raise ValueError(f"Goal '{goal}' has negative weights")
            total = sum(mapping.values())
            if abs(total - 100.0) > 1e-6:
                raise ValueError(f"Goal '{goal}' weights must sum to 100, got {total}")
        return self

    def with_override(self, override: VerdictConfigOverride | None) -> tuple[
        VerdictEngineConfig, dict[DimensionName, float] | None
    ]:
        """Apply optional per-request runtime overrides without mutating base config."""
        if override is None:
            return self, None

        data = self.model_dump()
        if override.T_go is not None:
            data["thresholds"]["T_go"] = override.T_go
        if override.T_no is not None:
            data["thresholds"]["T_no"] = override.T_no
        if override.floor is not None:
            data["thresholds"]["floor"] = override.floor
        if override.min_confidence is not None:
            data["confidence"]["min_confidence"] = override.min_confidence
        if override.hours_per_week_is_per_person is not None:
            data["gates"]["feasibility"]["hours_per_week_is_per_person"] = (
                override.hours_per_week_is_per_person
            )
        if override.profile_weights_version is not None:
            data["versions"]["profile_weights"] = override.profile_weights_version

        updated = VerdictEngineConfig.model_validate(data)
        return updated, override.weights


class ConfigRepository:
    """Loads and validates M11 configuration from disk (Kubernetes ConfigMap mount)."""

    def __init__(self, config_path: Path | None = None) -> None:
        self._config_path = config_path or self._resolve_default_path()
        self._config: VerdictEngineConfig | None = None

    @staticmethod
    def _resolve_default_path() -> Path:
        env_path = os.getenv("VERDICT_CONFIG_PATH")
        if env_path:
            return Path(env_path)
        config_dir = os.getenv("CONFIG_DIR")
        if config_dir:
            return Path(config_dir) / "verdict.yaml"
        repo_default = Path(__file__).resolve().parents[4] / "config" / "verdict.yaml"
        if repo_default.exists():
            return repo_default
        return Path("/app/config/verdict.yaml")

    @property
    def config_path(self) -> Path:
        return self._config_path

    def load(self) -> VerdictEngineConfig:
        """Read and validate YAML config from disk."""
        if not self._config_path.exists():
            raise FileNotFoundError(f"Verdict config file not found: {self._config_path}")
        raw = yaml.safe_load(self._config_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError(f"Verdict config must be a YAML mapping: {self._config_path}")
        self._config = VerdictEngineConfig.model_validate(raw)
        return self._config

    def get_config(self) -> VerdictEngineConfig:
        """Return cached validated config, loading from disk if needed."""
        if self._config is None:
            return self.load()
        return self._config

    def is_ready(self) -> bool:
        """Check that the config file exists and parses cleanly."""
        try:
            self.load()
            return True
        except Exception:
            return False
