"""M3 Orchestrator workflow state, run snapshot, pause/resume, U7/U8, and SSE schemas."""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from shared.schemas.analyst import NicheStatus
from shared.schemas.cards import IdeaCard, StudentProfile
from shared.schemas.critic import SkepticObjectionInput
from shared.schemas.scoring import DimensionName, DimensionScore
from shared.schemas.verdict import (
    ChallengeObjection,
    GateInputs,
    Verdict,
    VerdictConfigOverride,
)


class ValidateStep(StrEnum):
    """Explicit state machine stages matching Project.pdf Figure 3."""

    INTAKE = "intake"
    EVIDENCE = "evidence"
    SCORERS = "scorers"
    FEATURES = "features"
    VERDICT = "verdict"
    CHALLENGE = "challenge"
    STABILITY = "stability"
    CARD = "card"


class RunStatus(StrEnum):
    """Run lifecycle status including U4/U5 pauses and U10 abstention."""

    RUNNING = "running"
    AWAITING_ANSWER = "awaiting_answer"
    AWAITING_APPROVAL = "awaiting_approval"
    COMPLETED = "completed"
    DECLINED = "declined"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    FAILED = "failed"


ScoreLabel = Literal["measured", "override", "delta"]
ProgressEventType = Literal[
    "state",
    "agent",
    "tool_call",
    "spend",
    "clarify",
    "approval_required",
    "card",
    "error",
    "done",
]


class SpendSnapshot(BaseModel):
    """Cumulative spend counters tracked across an orchestrated run."""

    model_config = ConfigDict(extra="forbid")

    cost_usd: float = Field(default=0.0, ge=0.0)
    steps: int = Field(default=0, ge=0)
    tokens: int = Field(default=0, ge=0)
    pages: int = Field(default=0, ge=0)


class ClarifyingQuestion(BaseModel):
    """U5 question emitted only when the answer could flip a gate or borderline verdict."""

    model_config = ConfigDict(extra="forbid")

    question_id: str = Field(min_length=1)
    field: str = Field(min_length=1)
    prompt: str = Field(min_length=1)
    impact_reason: str = Field(min_length=1)
    required_for_verdict: bool = True


class ApprovalPrompt(BaseModel):
    """U4 budget approval request emitted when projected usage exceeds cap."""

    model_config = ConfigDict(extra="forbid")

    step: ValidateStep
    projected_cost_usd: float = Field(ge=0.0)
    projected_steps: int = Field(ge=0)
    projected_tokens: int = Field(ge=0)
    projected_pages: int = Field(ge=0)
    budget_limit_cost_usd: float = Field(gt=0.0)
    exceeded_limits: list[str] = Field(default_factory=list)
    reason: str = Field(min_length=1)


class RejectedChallengeRecord(BaseModel):
    """Rejected U8/Skeptic challenge preserved in run history with critic's reason."""

    model_config = ConfigDict(extra="forbid")

    dimension: DimensionName
    claim: str = Field(min_length=1)
    evidence_ids: list[str] = Field(default_factory=list)
    reason: str = Field(min_length=1)
    ts: str = Field(min_length=1)


class InsufficientEvidenceResult(BaseModel):
    """U10 structured INSUFFICIENT_EVIDENCE result when M9 abstains or required inputs lack."""

    model_config = ConfigDict(extra="forbid")

    verdict: Literal["INSUFFICIENT_EVIDENCE"] = "INSUFFICIENT_EVIDENCE"
    reason: str = Field(min_length=1)
    missing_dimensions: list[DimensionName] = Field(default_factory=list)
    abstain_reasons: dict[str, str] = Field(default_factory=dict)
    missing_fields: list[str] = Field(default_factory=list)
    evidence_gate: dict[str, Any] = Field(default_factory=dict)
    partial_scores: list[DimensionScore] = Field(default_factory=list)


class RunHistoryEntry(BaseModel):
    """Audit event recorded in the run snapshot history."""

    model_config = ConfigDict(extra="forbid")

    timestamp: str = Field(min_length=1)
    step: ValidateStep
    event: str = Field(min_length=1)
    detail: str = ""
    version: int | None = Field(default=None, ge=1)


class ProgressEvent(BaseModel):
    """Live progress stream payload served by GET /runs/{id}/events (SSE)."""

    model_config = ConfigDict(extra="forbid")

    event_id: int = Field(ge=1)
    run_id: str = Field(min_length=1)
    event_type: ProgressEventType
    step: ValidateStep | None = None
    agent: str | None = None
    tool: str | None = None
    message: str = Field(min_length=1)
    spend: SpendSnapshot = Field(default_factory=SpendSnapshot)
    data: dict[str, Any] = Field(default_factory=dict)
    ts: str = Field(min_length=1)


class RunVersionRecord(BaseModel):
    """Immutable snapshot of a single verdict version (v1, v2, ...) for U7/U8 history."""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    created_at: str = Field(min_length=1)
    trigger: Literal["validate", "challenge", "whatif"]
    verdict: Verdict | None = None
    insufficient_evidence: InsufficientEvidenceResult | None = None
    gate_inputs: GateInputs | None = None
    gate_sources: dict[str, str] = Field(default_factory=dict)
    score_labels: dict[DimensionName, ScoreLabel] = Field(default_factory=dict)
    score_overrides: dict[DimensionName, float] = Field(default_factory=dict)
    rerun_steps: list[ValidateStep] = Field(default_factory=list)
    skipped_steps: list[ValidateStep] = Field(default_factory=list)
    step_hashes: dict[str, str] = Field(default_factory=dict)


class ValidateRequest(BaseModel):
    """Input payload for POST /validate starting or executing a Validate workflow run."""

    model_config = ConfigDict(extra="forbid")

    run_id: str | None = Field(default=None, min_length=1)
    idea: IdeaCard
    profile: StudentProfile
    estimated_hours: float | None = Field(default=None, gt=0.0)
    m6_query: str | None = None
    initial_challenges: list[SkepticObjectionInput] = Field(default_factory=list)
    skip_clarifying_questions: bool = False


class AnswerRequest(BaseModel):
    """Input payload for POST /runs/{id}/answer resolving U5 clarifying questions."""

    model_config = ConfigDict(extra="forbid")

    estimated_hours: float | None = Field(default=None, gt=0.0)
    answers: dict[str, str] = Field(default_factory=dict)


class ApprovalDecisionRequest(BaseModel):
    """Input payload for POST /runs/{id}/approve accepting or declining a costly step."""

    model_config = ConfigDict(extra="forbid")

    approved: bool
    reason: str | None = None


class ChallengeRunRequest(BaseModel):
    """Input payload for POST /runs/{id}/challenge (U8 Critic re-check -> M11 update)."""

    model_config = ConfigDict(extra="forbid")

    objections: list[SkepticObjectionInput] = Field(min_length=1)
    use_judge: bool = True


class WhatIfRunRequest(BaseModel):
    """Input payload for POST /runs/{id}/whatif triggering selective step re-execution."""

    model_config = ConfigDict(extra="forbid")

    profile: StudentProfile | None = None
    estimated_hours: float | None = Field(default=None, gt=0.0)
    score_overrides: dict[DimensionName, float] = Field(default_factory=dict)
    score_deltas: dict[DimensionName, float] = Field(default_factory=dict)
    config: VerdictConfigOverride | None = None
    apply_best_change: bool = False

    @model_validator(mode="after")
    def validate_override_conflicts(self) -> WhatIfRunRequest:
        for dim, val in self.score_overrides.items():
            if not (0.0 <= val <= 5.0):
                raise ValueError(f"score_overrides[{dim}] must be between 0 and 5, got {val}")
        for dim in self.score_overrides:
            if dim in self.score_deltas:
                raise ValueError(f"Cannot pass both score_overrides and score_deltas for {dim}")
        return self


class RunSnapshot(BaseModel):
    """Full observable state returned by POST /validate, GET /runs/{id}, and resume endpoints."""

    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(min_length=1)
    idea_id: str = Field(min_length=1)
    status: RunStatus
    current_step: ValidateStep
    version: int = Field(default=0, ge=0)
    verdict: Verdict | None = None
    insufficient_evidence: InsufficientEvidenceResult | None = None
    versions: list[RunVersionRecord] = Field(default_factory=list)
    gate_inputs: GateInputs | None = None
    gate_sources: dict[str, str] = Field(default_factory=dict)
    missing_fields: list[str] = Field(default_factory=list)
    pending_questions: list[ClarifyingQuestion] = Field(default_factory=list)
    pending_approval: ApprovalPrompt | None = None
    accepted_challenges: list[ChallengeObjection] = Field(default_factory=list)
    rejected_challenges: list[RejectedChallengeRecord] = Field(default_factory=list)
    trend_growth: float | None = None
    trend_matched: bool | None = None
    trend_niche: str | None = None
    trend_status: NicheStatus | None = None
    spend: SpendSnapshot = Field(default_factory=SpendSnapshot)
    trace_ids: list[str] = Field(default_factory=list)
    history: list[RunHistoryEntry] = Field(default_factory=list)
    error: str | None = None


class DiscoverRequest(BaseModel):
    """Placeholder contract for POST /discover (implemented by M8 in a later milestone)."""

    model_config = ConfigDict(extra="forbid")

    profile: StudentProfile
    niche: str | None = None
    run_id: str | None = None


class DiscoverStubResponse(BaseModel):
    """Structured 501 Not Implemented response emitted by the Discover stub interface."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["not_implemented"] = "not_implemented"
    workflow: Literal["discover"] = "discover"
    detail: str = Field(min_length=1)
