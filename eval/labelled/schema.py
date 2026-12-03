"""Pydantic schema for the hand-labelled M11 tuning/evaluation dataset."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from shared.schemas import (
    ALL_DIMENSIONS,
    ChallengeObjection,
    DimensionScore,
    GateInputs,
    StudentProfile,
    VerdictLabel,
    VerdictRequest,
)

RowStatus = Literal["PLACEHOLDER", "LABELLED"]


class LabelledIdeaRow(BaseModel):
    """Single evaluation case matching the template and labelled_set JSON format."""

    model_config = ConfigDict(extra="forbid")

    status: RowStatus = "PLACEHOLDER"
    idea_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    profile: StudentProfile
    gate_inputs: GateInputs
    scores: list[DimensionScore]
    challenges: list[ChallengeObjection] = Field(default_factory=list)
    expected_verdict: VerdictLabel
    labelled_by: str = Field(min_length=1)
    notes: str = Field(min_length=1)

    @model_validator(mode="after")
    def validate_six_unique_dimensions(self) -> LabelledIdeaRow:
        if len(self.scores) != len(ALL_DIMENSIONS):
            raise ValueError(f"Expected 6 dimension scores, got {len(self.scores)}")
        dims = [item.dimension for item in self.scores]
        if len(set(dims)) != len(ALL_DIMENSIONS):
            raise ValueError("Duplicate dimensions in scores list")
        return self

    def is_placeholder(self) -> bool:
        """Return True if this row is a placeholder and not a real human label."""
        return (
            self.status == "PLACEHOLDER"
            or self.labelled_by.strip().upper().startswith("PLACEHOLDER")
            or self.idea_id.strip().upper().startswith("PLACEHOLDER")
        )

    def to_verdict_request(self, run_id: str = "eval_tune") -> VerdictRequest:
        """Convert a labelled row into an M11 VerdictRequest."""
        return VerdictRequest(
            idea_id=self.idea_id,
            version=1,
            run_id=run_id,
            scores=self.scores,
            profile=self.profile,
            gate_inputs=self.gate_inputs,
            challenges=self.challenges,
        )


class LabelledDataset(BaseModel):
    """Top-level JSON container for labelled evaluation datasets."""

    model_config = ConfigDict(extra="forbid")

    dataset_version: str = Field(min_length=1)
    description: str = Field(min_length=1)
    rows: list[LabelledIdeaRow]
