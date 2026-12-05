"""Verdict engine request, response, and gate schemas (Project_Guide.pdf Section 2.3)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from shared.schemas.cards import StudentProfile
from shared.schemas.scoring import ALL_DIMENSIONS, DimensionName, DimensionScore

VerdictLabel = Literal["GO", "PIVOT", "NO-GO", "INSUFFICIENT_EVIDENCE"]
StabilityLabel = Literal["STABLE", "BORDERLINE"]
GateDecision = Literal["pass", "fail"]


class GateInputs(BaseModel):
    """Explicit non-LLM inputs evaluated by M11 hard gates before scoring."""

    model_config = ConfigDict(extra="forbid")

    n_sources: int = Field(ge=0)
    n_platforms: int = Field(ge=0)
    estimated_hours: float = Field(ge=0.0)
    risk_blocker: str | None = None
    duplicate_product: str | None = None


class ChallengeObjection(BaseModel):
    """Skeptic objection reviewed by M12 Critic before M11 adjusts scores."""

    model_config = ConfigDict(extra="forbid")

    dimension: DimensionName
    claim: str = Field(min_length=1)
    evidence_ids: list[str] = Field(default_factory=list)
    accepted: bool = False


class VerdictConfigOverride(BaseModel):
    """Optional per-request M11 configuration overrides matching Guide Section 3."""

    model_config = ConfigDict(extra="forbid")

    weights: dict[DimensionName, float] | None = None
    T_go: float | None = Field(default=None, ge=0.0, le=100.0)
    T_no: float | None = Field(default=None, ge=0.0, le=100.0)
    floor: float | None = Field(default=None, ge=0.0, le=5.0)
    min_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    hours_per_week_is_per_person: bool | None = None
    profile_weights_version: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def validate_weights_and_thresholds(self) -> VerdictConfigOverride:
        if self.weights is not None:
            missing = set(ALL_DIMENSIONS) - set(self.weights.keys())
            if missing:
                missing_list = sorted(missing)
                raise ValueError(f"weights must contain all 6 dimensions; missing: {missing_list}")
            if any(w < 0 for w in self.weights.values()):
                raise ValueError("weights must be non-negative")
            total = sum(self.weights.values())
            if abs(total - 100.0) > 1e-6:
                raise ValueError(f"weights must sum to 100, got {total}")
        if self.T_go is not None and self.T_no is not None and self.T_no > self.T_go:
            raise ValueError(f"T_no ({self.T_no}) cannot exceed T_go ({self.T_go})")
        return self


def _validate_six_unique_scores(scores: list[DimensionScore]) -> list[DimensionScore]:
    if len(scores) != len(ALL_DIMENSIONS):
        raise ValueError(f"Exactly 6 dimension scores are required, got {len(scores)}")
    dims = [s.dimension for s in scores]
    if len(set(dims)) != len(ALL_DIMENSIONS):
        raise ValueError("Duplicate dimension entries are not allowed in scores")
    return scores


class VerdictRequest(BaseModel):
    """Input payload for M11 POST /verdict."""

    model_config = ConfigDict(extra="forbid")

    idea_id: str = Field(min_length=1)
    version: int = Field(default=1, ge=1)
    run_id: str = Field(min_length=1)
    scores: list[DimensionScore]
    profile: StudentProfile
    gate_inputs: GateInputs
    challenges: list[ChallengeObjection] = Field(default_factory=list)
    config: VerdictConfigOverride | None = None

    @model_validator(mode="after")
    def validate_scores(self) -> VerdictRequest:
        _validate_six_unique_scores(self.scores)
        return self


class WhatIfRequest(VerdictRequest):
    """Input payload for M11 POST /whatif supporting explicit overrides or auto-search."""

    model_config = ConfigDict(extra="forbid")

    score_overrides: dict[DimensionName, float] = Field(default_factory=dict)
    score_deltas: dict[DimensionName, float] = Field(default_factory=dict)
    estimated_hours_override: float | None = Field(default=None, ge=0.0)
    apply_best_change: bool = False
    increment_version: bool = True

    @model_validator(mode="after")
    def validate_whatif_inputs(self) -> WhatIfRequest:
        for dim, val in self.score_overrides.items():
            if not (0.0 <= val <= 5.0):
                raise ValueError(f"score_overrides[{dim}] must be between 0 and 5, got {val}")
        for dim in self.score_overrides:
            if dim in self.score_deltas:
                raise ValueError(f"Cannot pass both score_overrides and score_deltas for {dim}")
        return self


class GateResults(BaseModel):
    """Hard gate results in Guide Section 2.3 format."""

    model_config = ConfigDict(extra="forbid")

    evidence: GateDecision
    feasibility: GateDecision
    risk: GateDecision
    duplicate: GateDecision


class ThresholdSnapshot(BaseModel):
    """Threshold values applied to produce the verdict (Guide Section 2.3)."""

    model_config = ConfigDict(extra="forbid")

    T_go: float
    T_no: float
    floor: float


class WhatIfSuggestion(BaseModel):
    """Proposed minimal change that yields GO (Guide Section 2.3)."""

    model_config = ConfigDict(extra="forbid")

    change: str = Field(min_length=1)
    new_score: float = Field(ge=0.0, le=100.0)
    new_verdict: VerdictLabel
    dimension: DimensionName | None = None
    delta: float | None = None
    new_dimension_score: float | None = None
    new_stability: StabilityLabel | None = None
    target_scores: dict[DimensionName, float] = Field(default_factory=dict)


class SensitivitySummary(BaseModel):
    """Perturbation summary across weight and score sensitivity runs (Guide Section 2.3)."""

    model_config = ConfigDict(extra="forbid")

    runs: int = Field(ge=0)
    flipped: int = Field(ge=0)
    flipped_cases: list[str] = Field(default_factory=list)


class VerdictVersions(BaseModel):
    """Version tags recorded on every verdict (Guide Section 2.3)."""

    model_config = ConfigDict(extra="forbid")

    engine: str = Field(min_length=1)
    rubrics: str = Field(min_length=1)
    profile_weights: str = Field(min_length=1)


class Verdict(BaseModel):
    """Deterministic verdict output from M11 (Guide Section 2.3)."""

    model_config = ConfigDict(extra="forbid")

    idea_id: str = Field(min_length=1)
    version: int = Field(ge=1)
    run_id: str = Field(min_length=1)
    verdict: VerdictLabel
    stability: StabilityLabel
    score: float = Field(ge=0.0, le=100.0)
    confidence: float = Field(ge=0.0, le=1.0)
    gates: GateResults
    weights: dict[str, float]
    thresholds: ThresholdSnapshot
    scores: list[DimensionScore]
    weakest_dimension: DimensionName | None = None
    what_would_make_go: list[WhatIfSuggestion] = Field(default_factory=list)
    sensitivity: SensitivitySummary
    versions: VerdictVersions
    gate_reasons: dict[str, str] = Field(default_factory=dict)
    verdict_reason: str = ""
