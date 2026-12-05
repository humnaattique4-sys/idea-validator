"""API request/response models for M6, M13, M2, and M3."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from .cards import EvidenceItem, IdeaCard, StudentProfile
from .trace import TraceRecord
from .verdict import Verdict

RunStatus = Literal[
    "queued",
    "running",
    "waiting_approval",
    "waiting_answer",
    "completed",
    "failed",
]
RunKind = Literal["discover", "validate"]
RunEventType = Literal[
    "agent_started",
    "tool_call",
    "llm_call",
    "cost_update",
    "approval_required",
    "question",
    "verdict",
    "error",
    "done",
]


# --- M6 Knowledge Base ---


class SearchFilters(BaseModel):
    """Metadata filters supported by M6 POST /search."""

    model_config = ConfigDict(extra="forbid")

    source: list[str] | None = None
    niche: list[str] | None = None
    date_from: str | None = None
    date_to: str | None = None


class SearchRequest(BaseModel):
    """Input payload for M6 POST /search."""

    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1)
    filters: SearchFilters | dict[str, Any] = Field(default_factory=SearchFilters)
    top_k: int = Field(default=10, ge=1, le=100)


class SearchResponse(BaseModel):
    """Output payload for M6 POST /search (EvidenceItem-only)."""

    model_config = ConfigDict(extra="forbid")

    items: list[EvidenceItem] = Field(default_factory=list)
    total: int = Field(ge=0)
    cache_hit: bool = False
    latency_ms: float = Field(default=0.0, ge=0.0)


class CardsListResponse(BaseModel):
    """Output payload for M6 GET /cards (IdeaCard list with paging)."""

    model_config = ConfigDict(extra="forbid")

    cards: list[IdeaCard] = Field(default_factory=list)
    total: int = Field(ge=0)
    limit: int = Field(default=50, ge=1, le=500)
    offset: int = Field(default=0, ge=0)


# --- M13 AgenticOps ---


class TraceCreateResponse(BaseModel):
    """Acknowledgement returned by M13 POST /trace."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["recorded"] = "recorded"
    run_id: str = Field(min_length=1)
    step_id: int = Field(ge=0)


class RunTraceResponse(BaseModel):
    """Full run trace returned by M13 GET /runs/{id}/trace."""

    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(min_length=1)
    records: list[TraceRecord] = Field(default_factory=list)
    total_cost_usd: float = Field(default=0.0, ge=0.0)
    total_tokens_in: int = Field(default=0, ge=0)
    total_tokens_out: int = Field(default=0, ge=0)
    total_latency_ms: float = Field(default=0.0, ge=0.0)


# --- M2 Profile, Session, and Cache ---


class RunCreateRequest(BaseModel):
    """Payload to create a run record in M2."""

    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(min_length=1)
    user_id: str = Field(min_length=1)
    kind: RunKind
    idea_id: str | None = None
    niche: str | None = None
    profile_version: int = Field(default=1, ge=1)


class RunRecord(BaseModel):
    """Stored run state returned by M2 and M1 GET /runs/{id}."""

    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(min_length=1)
    user_id: str = Field(min_length=1)
    kind: RunKind
    status: RunStatus
    idea_id: str | None = None
    profile_version: int = Field(default=1, ge=1)
    rubric_version: str = Field(default="r1", min_length=1)
    cost_usd: float = Field(default=0.0, ge=0.0)
    latency_ms: float = Field(default=0.0, ge=0.0)
    created_at: str = Field(min_length=1)
    updated_at: str = Field(min_length=1)
    error: str | None = None


class StoredVerdictRecord(BaseModel):
    """Persisted or cached verdict record managed by M2."""

    model_config = ConfigDict(extra="forbid")

    verdict_id: str = Field(min_length=1)
    idea_id: str = Field(min_length=1)
    version: int = Field(ge=1)
    run_id: str = Field(min_length=1)
    profile_version: int = Field(default=1, ge=1)
    rubric_version: str = Field(min_length=1)
    verdict: Verdict
    cache_hit: bool = False
    created_at: str = Field(min_length=1)


# --- M3 Orchestrator ---


class DiscoverRequest(BaseModel):
    """Input payload for M1/M3 POST /discover."""

    model_config = ConfigDict(extra="forbid")

    user_id: str = Field(min_length=1)
    profile: StudentProfile
    niche: str | None = None
    run_id: str | None = None


class DiscoverResponse(BaseModel):
    """Output payload for M1/M3 POST /discover."""

    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(min_length=1)
    status: RunStatus = "queued"


class ValidateRequest(BaseModel):
    """Input payload for M1/M3 POST /validate."""

    model_config = ConfigDict(extra="forbid")

    user_id: str = Field(min_length=1)
    profile: StudentProfile
    idea_title: str = Field(min_length=1)
    idea_text: str = Field(min_length=1)
    idea_id: str | None = None
    run_id: str | None = None


class ValidateResponse(BaseModel):
    """Output payload for M1/M3 POST /validate."""

    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(min_length=1)
    idea_id: str = Field(min_length=1)
    status: RunStatus = "queued"


class RunEvent(BaseModel):
    """SSE event payload emitted by M3/M1 GET /runs/{id}/events."""

    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(min_length=1)
    event: RunEventType
    seq: int = Field(ge=0)
    ts: str = Field(min_length=1)
    agent: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)


class ApproveRequest(BaseModel):
    """Input payload for M1/M3 POST /runs/{id}/approve."""

    model_config = ConfigDict(extra="forbid")

    approved: bool
    reason: str | None = None


class ApproveResponse(BaseModel):
    """Output payload for M1/M3 POST /runs/{id}/approve."""

    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(min_length=1)
    approved: bool
    status: RunStatus
