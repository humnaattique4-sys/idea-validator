"""M12 Critic and Guardrails Pydantic schemas (claim check, challenges, input rail, budgets)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from shared.schemas.cards import EvidenceItem
from shared.schemas.scoring import DimensionName
from shared.schemas.verdict import ChallengeObjection


class BudgetConfig(BaseModel):
    """Per-run execution caps loaded from config/budgets.yaml (Guide Section 7)."""

    model_config = ConfigDict(extra="forbid")

    max_cost_usd: float = Field(gt=0.0)
    max_steps: int = Field(ge=1)
    max_tokens: int = Field(ge=1)
    max_pages: int = Field(ge=1)


class ClaimInput(BaseModel):
    """Single claim with cited evidence_ids submitted to M12 POST /check."""

    model_config = ConfigDict(extra="forbid")

    claim_id: str | None = None
    claim: str = Field(min_length=1)
    evidence_ids: list[str] = Field(default_factory=list)


class ClaimCheckRequest(BaseModel):
    """Input payload for M12 POST /check."""

    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(default="critic_run", min_length=1)
    claims: list[ClaimInput] = Field(min_length=1)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    use_judge: bool = True


class ClaimCheckResult(BaseModel):
    """Per-claim verification decision from M12."""

    model_config = ConfigDict(extra="forbid")

    claim_id: str | None = None
    claim: str
    supported: bool
    reason: str = Field(min_length=1)
    valid_evidence_ids: list[str] = Field(default_factory=list)
    invented_evidence_ids: list[str] = Field(default_factory=list)
    quote_overlap: float = Field(ge=0.0, le=1.0)
    downgraded_by_judge: bool = False
    judge_fallback_used: bool = False


class ClaimCheckResponse(BaseModel):
    """Output payload for M12 POST /check."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    results: list[ClaimCheckResult]
    injection_flags: list[str] = Field(default_factory=list)


class SkepticObjectionInput(BaseModel):
    """Raw Skeptic objection evaluated by M12 before passing to M11."""

    model_config = ConfigDict(extra="forbid")

    dimension: DimensionName
    claim: str = Field(min_length=1)
    evidence_ids: list[str] = Field(default_factory=list)


class ChallengeCheckRequest(BaseModel):
    """Input payload for M12 POST /challenge (returns M11-ready ChallengeObjections)."""

    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(default="critic_run", min_length=1)
    objections: list[SkepticObjectionInput] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    use_judge: bool = True


class ChallengeCheckResponse(BaseModel):
    """Output payload for M12 POST /challenge matching M11 ChallengeObjection schema."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    objections: list[ChallengeObjection] = Field(default_factory=list)
    results: list[ClaimCheckResult] = Field(default_factory=list)
    injection_flags: list[str] = Field(default_factory=list)


class U8ChallengeRequest(BaseModel):
    """Input payload for U8 single-claim Challenge re-check (defend or remove)."""

    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(default="critic_u8", min_length=1)
    claim: ClaimInput
    evidence: list[EvidenceItem] = Field(default_factory=list)
    use_judge: bool = True


class U8ChallengeResponse(BaseModel):
    """Output payload for U8 single-claim Challenge re-check."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    decision: Literal["defend", "remove"]
    supported: bool
    reason: str
    valid_evidence_ids: list[str] = Field(default_factory=list)
    invented_evidence_ids: list[str] = Field(default_factory=list)
    injection_flags: list[str] = Field(default_factory=list)


class InputRailRequest(BaseModel):
    """Input payload for M12 POST /input-rail (idea text or clarifying answers)."""

    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(default="critic_input", min_length=1)
    input_type: Literal["idea_text", "clarifying_answer"] = "idea_text"
    text: str


class InputRailResponse(BaseModel):
    """Output payload for M12 POST /input-rail."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    allowed: bool
    action: Literal["allow", "sanitize", "reject"]
    sanitized_text: str
    reason: str
    flags: list[str] = Field(default_factory=list)


class ApprovalCheckRequest(BaseModel):
    """Input payload for M12 POST /approval-check (U4 budget gate)."""

    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(default="critic_budget", min_length=1)
    current_cost_usd: float = Field(ge=0.0)
    current_steps: int = Field(ge=0)
    current_tokens: int = Field(ge=0)
    current_pages: int = Field(default=0, ge=0)
    estimated_next_cost_usd: float = Field(default=0.0, ge=0.0)
    estimated_next_steps: int = Field(default=0, ge=0)
    estimated_next_tokens: int = Field(default=0, ge=0)
    estimated_next_pages: int = Field(default=0, ge=0)
    budget: BudgetConfig | None = None


class ApprovalCheckResponse(BaseModel):
    """Output payload for M12 POST /approval-check."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    decision: Literal["allow", "require_approval"]
    current_cost_usd: float
    estimated_next_cost_usd: float
    projected_cost_usd: float
    budget_limit_cost_usd: float
    exceeded_limits: list[str] = Field(default_factory=list)
    reason: str
