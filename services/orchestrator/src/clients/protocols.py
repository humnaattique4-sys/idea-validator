"""Client protocols and shared transport exceptions for M3 Orchestrator."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from shared.schemas import (
    ApprovalCheckRequest,
    ApprovalCheckResponse,
    ChallengeCheckRequest,
    ChallengeCheckResponse,
    DiscoverRequest,
    DiscoverStubResponse,
    EvidenceItem,
    IdeaCard,
    InputRailRequest,
    InputRailResponse,
    TraceRecord,
    TrendGrowthRequest,
    TrendGrowthResponse,
    U8ChallengeRequest,
    U8ChallengeResponse,
    ValidateScoresRequest,
    ValidateScoresResponse,
    Verdict,
    VerdictRequest,
    WhatIfRequest,
)


class ClientTimeoutError(TimeoutError):
    """Raised when a downstream service call exceeds its timeout."""


class ClientTransportError(RuntimeError):
    """Raised when a downstream service returns an HTTP/transport failure."""


@runtime_checkable
class M6Client(Protocol):
    """Interface for M6 Knowledge Base retrieval (POST /search & card lookup)."""

    async def search(
        self,
        query: str,
        filters: dict[str, Any] | None = None,
        *,
        timeout_s: float | None = None,
    ) -> list[EvidenceItem]:
        """Search M6 Knowledge Base for evidence items citing card_ids."""
        ...

    async def search_cards(
        self,
        query: str,
        filters: dict[str, Any] | None = None,
        *,
        timeout_s: float | None = None,
    ) -> list[IdeaCard]:
        """Retrieve M6 IdeaCards matching query/filters for duplicate verification."""
        ...


@runtime_checkable
class M7Client(Protocol):
    """Interface for M7 Niche and Trend Analyst (POST /trend-growth)."""

    async def trend_growth(
        self,
        request: TrendGrowthRequest,
        *,
        timeout_s: float | None = None,
    ) -> TrendGrowthResponse:
        """Look up matched niche trend_growth (or null when unmatched)."""
        ...


@runtime_checkable
class M9Client(Protocol):
    """Interface for M9 Validation Agents (POST /validate-scores)."""

    async def validate_scores(
        self,
        request: ValidateScoresRequest,
        *,
        timeout_s: float | None = None,
    ) -> ValidateScoresResponse:
        """Execute M9 scorers returning up to 6 grounded DimensionScores + abstains."""
        ...


@runtime_checkable
class M11Client(Protocol):
    """Interface for M11 Verdict Engine (POST /verdict & POST /whatif)."""

    async def compute_verdict(
        self,
        request: VerdictRequest,
        *,
        timeout_s: float | None = None,
    ) -> Verdict:
        """Compute deterministic verdict from 6 scores and explicit gate inputs."""
        ...

    async def compute_whatif(
        self,
        request: WhatIfRequest,
        *,
        timeout_s: float | None = None,
    ) -> Verdict:
        """Compute what-if verdict and return incremented version."""
        ...


@runtime_checkable
class M12Client(Protocol):
    """Interface for M12 Critic & Guardrails (input rail, approval, challenge)."""

    async def check_input(
        self,
        request: InputRailRequest,
        *,
        timeout_s: float | None = None,
    ) -> InputRailResponse:
        """Validate/sanitize user idea text or clarifying answers."""
        ...

    async def check_approval(
        self,
        request: ApprovalCheckRequest,
        *,
        timeout_s: float | None = None,
    ) -> ApprovalCheckResponse:
        """Check cumulative+projected spend against ConfigMap budget caps."""
        ...

    async def review_challenges(
        self,
        request: ChallengeCheckRequest,
        *,
        timeout_s: float | None = None,
    ) -> ChallengeCheckResponse:
        """Verify Skeptic objections against evidence returning ChallengeObjections."""
        ...

    async def challenge_claim(
        self,
        request: U8ChallengeRequest,
        *,
        timeout_s: float | None = None,
    ) -> U8ChallengeResponse:
        """Evaluate a single U8 claim challenge."""
        ...


@runtime_checkable
class M13Client(Protocol):
    """Interface for M13 AgenticOps tracing (POST /trace)."""

    async def trace(
        self,
        record: TraceRecord,
        *,
        timeout_s: float | None = None,
    ) -> None:
        """Persist a single TraceRecord for every decision, tool, and agent call."""
        ...


@runtime_checkable
class DiscoverWorkflow(Protocol):
    """Interface for the M8 Discover workflow (stubbed until M8 is integrated)."""

    async def discover(self, request: DiscoverRequest) -> DiscoverStubResponse:
        """Run or report status of Discover workflow."""
        ...
