"""M9 Validation agent request, response, and abstain schemas."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, model_validator

from shared.schemas.analyst import NicheStatus
from shared.schemas.cards import IdeaCard, StudentProfile
from shared.schemas.scoring import ALL_DIMENSIONS, DimensionName, DimensionScore


class AbstainResult(BaseModel):
    """Structured abstention emitted when a scorer lacks grounded evidence or valid output."""

    model_config = ConfigDict(extra="forbid")

    dimension: DimensionName
    reason: str = Field(min_length=1)
    missing: list[str] = Field(default_factory=list)


class ValidateScoresRequest(BaseModel):
    """Input payload for M9 POST /validate-scores."""

    model_config = ConfigDict(extra="forbid")

    idea: IdeaCard
    profile: StudentProfile
    run_id: str = Field(min_length=1)
    trend_growth: float | None = None
    trend_matched: bool | None = None
    trend_niche: str | None = None
    trend_status: NicheStatus | None = None


class ValidateScoresResponse(BaseModel):
    """Output payload for M9 POST /validate-scores (up to 6 scores + abstains)."""

    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(min_length=1)
    idea_id: str = Field(min_length=1)
    scores: list[DimensionScore] = Field(default_factory=list)
    abstains: list[AbstainResult] = Field(default_factory=list)
    injection_flags: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_dimension_coverage_and_evidence(self) -> ValidateScoresResponse:
        for score in self.scores:
            if not score.evidence_ids:
                raise ValueError(
                    f"Scored dimension '{score.dimension.value}' must cite at least one evidence_id"
                )
        scored_dims = [s.dimension for s in self.scores]
        abstain_dims = [a.dimension for a in self.abstains]
        combined = scored_dims + abstain_dims
        if len(combined) != len(set(combined)):
            raise ValueError("Duplicate dimension found across scores and abstains")
        if set(combined) != set(ALL_DIMENSIONS):
            missing = sorted(d.value for d in set(ALL_DIMENSIONS) - set(combined))
            raise ValueError(
                "Response must cover all 6 dimensions across scores and abstains; "
                f"missing: {missing}"
            )
        return self
