"""Dimension score schemas matching Project_Guide.pdf Section 2.2."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class DimensionName(StrEnum):
    """Canonical six dimensions evaluated for every idea (Project.pdf Section 5.1)."""

    DEMAND_PAIN = "demand_pain"
    COMPETITION = "competition"
    DIFFERENTIATION = "differentiation"
    FEASIBILITY = "feasibility"
    RISK = "risk"
    LEARNING = "learning"


FIRST_FIVE_DIMENSIONS: tuple[DimensionName, ...] = (
    DimensionName.DEMAND_PAIN,
    DimensionName.COMPETITION,
    DimensionName.DIFFERENTIATION,
    DimensionName.FEASIBILITY,
    DimensionName.RISK,
)

ALL_DIMENSIONS: tuple[DimensionName, ...] = (
    *FIRST_FIVE_DIMENSIONS,
    DimensionName.LEARNING,
)


class DimensionScore(BaseModel):
    """Evidence-backed dimension score from M9/M10 (Guide Section 2.2)."""

    model_config = ConfigDict(extra="forbid")

    dimension: DimensionName
    score: float = Field(ge=0.0, le=5.0)
    confidence: float = Field(ge=0.0, le=1.0)
    evidence_ids: list[str]
    features: dict[str, Any] = Field(default_factory=dict)
    reason: str = Field(min_length=1)
    rubric_version: str = Field(min_length=1)
    model: str = Field(min_length=1)
