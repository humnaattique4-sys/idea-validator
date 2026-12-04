"""M8 Idea Generator (Ideator, Gap Analyst, Skeptic) schemas."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from shared.schemas.analyst import NicheGap
from shared.schemas.cards import IdeaCard, StudentProfile
from shared.schemas.scoring import DimensionName

DropStage = Literal[
    "ideator",
    "evidence_check",
    "hours_check",
    "duplicate_check",
    "gap_analyst",
    "skeptic",
]

StoppedReason = Literal[
    "converged",
    "max_rounds_reached",
    "budget_approval_required",
    "no_candidates",
    "model_fallback_exhausted",
]


class IdeatorProposalItem(BaseModel):
    """Single candidate idea emitted by the Ideator agent model."""

    model_config = ConfigDict(extra="forbid")

    idea_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    problem: str = Field(min_length=1)
    customer: str = Field(min_length=1)
    features: list[str] = Field(default_factory=list)
    niche_tags: list[str] = Field(default_factory=list)
    estimated_hours: float = Field(ge=0.0)
    evidence_ids: list[str] = Field(default_factory=list)


class IdeatorOutput(BaseModel):
    """Validated JSON output schema for the Ideator agent."""

    model_config = ConfigDict(extra="forbid")

    ideas: list[IdeatorProposalItem] = Field(default_factory=list)


class GapAnalystEnrichment(BaseModel):
    """Evidence-backed complaints and missing features added by Gap Analyst."""

    model_config = ConfigDict(extra="forbid")

    idea_id: str = Field(min_length=1)
    complaints: list[str] = Field(default_factory=list)
    missing_features: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)


class GapAnalystOutput(BaseModel):
    """Validated JSON output schema for the Gap Analyst agent."""

    model_config = ConfigDict(extra="forbid")

    enrichments: list[GapAnalystEnrichment] = Field(default_factory=list)


class SkepticObjectionItem(BaseModel):
    """Single Skeptic objection targeting a proposed idea."""

    model_config = ConfigDict(extra="forbid")

    idea_id: str = Field(min_length=1)
    dimension: DimensionName
    claim: str = Field(min_length=1)
    evidence_ids: list[str] = Field(default_factory=list)
    fatal: bool = True


class SkepticOutput(BaseModel):
    """Validated JSON output schema for the Skeptic agent."""

    model_config = ConfigDict(extra="forbid")

    objections: list[SkepticObjectionItem] = Field(default_factory=list)


class ProposedIdea(BaseModel):
    """Surviving idea returned by M8 POST /generate (always cites evidence_ids)."""

    model_config = ConfigDict(extra="forbid")

    idea_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    problem: str = Field(min_length=1)
    customer: str = Field(min_length=1)
    features: list[str] = Field(default_factory=list)
    niche_tags: list[str] = Field(default_factory=list)
    estimated_hours: float = Field(ge=0.0)
    evidence_ids: list[str] = Field(min_length=1)
    complaints: list[str] = Field(default_factory=list)
    missing_features: list[str] = Field(default_factory=list)
    caveats: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_citations(self) -> ProposedIdea:
        if not self.evidence_ids:
            raise ValueError("ProposedIdea must cite at least one evidence_id")
        return self


class DroppedIdea(BaseModel):
    """Rejected or Skeptic-defeated idea with explicit drop reason."""

    model_config = ConfigDict(extra="forbid")

    idea_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    reason: str = Field(min_length=1)
    stage: DropStage
    evidence_ids: list[str] = Field(default_factory=list)


class GenerateRequest(BaseModel):
    """Input payload for M8 POST /generate."""

    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(default="ideation_run", min_length=1)
    profile: StudentProfile
    niche: str | None = None
    cards: list[IdeaCard] | None = None
    gaps: list[NicheGap] | None = None


class GenerateResponse(BaseModel):
    """Output payload for M8 POST /generate."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    surviving_ideas: list[ProposedIdea] = Field(default_factory=list)
    dropped_ideas: list[DroppedIdea] = Field(default_factory=list)
    rounds_used: int = Field(ge=0)
    stopped_reason: StoppedReason
    approval_cost_usd: float | None = None
    exceeded_limits: list[str] = Field(default_factory=list)
    trace_ids: list[int] = Field(default_factory=list)
    injection_flags: list[str] = Field(default_factory=list)
