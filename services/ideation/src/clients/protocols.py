"""Client protocols for M6, M7, M12, M13, and ideation models."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from prompts.loader import PromptSpec
from shared.schemas import (
    ApprovalCheckRequest,
    ApprovalCheckResponse,
    ChallengeCheckRequest,
    ChallengeCheckResponse,
    ClaimCheckRequest,
    ClaimCheckResponse,
    EvidenceItem,
    IdeaCard,
    NicheGap,
    NicheSummary,
    TraceRecord,
)


class IdeationClientTimeoutError(TimeoutError):
    """Raised when a downstream client or model call times out."""


class IdeationClientTransportError(RuntimeError):
    """Raised when a downstream client or model call encounters a transport error."""


@runtime_checkable
class M6Client(Protocol):
    """Interface for fetching IdeaCards and ranked EvidenceItems from M6."""

    async def fetch_cards(
        self,
        query: str = "*",
        filters: dict[str, Any] | None = None,
        *,
        timeout_s: float | None = None,
    ) -> list[IdeaCard]:
        ...

    async def search_evidence(
        self,
        query: str,
        filters: dict[str, Any] | None = None,
        *,
        timeout_s: float | None = None,
    ) -> list[EvidenceItem]:
        ...


@runtime_checkable
class M7Client(Protocol):
    """Interface for retrieving gaps and niches from M7 Analyst."""

    async def get_gaps(self, *, timeout_s: float | None = None) -> list[NicheGap]:
        ...

    async def get_niches(self, *, timeout_s: float | None = None) -> list[NicheSummary]:
        ...


@runtime_checkable
class M12Client(Protocol):
    """Interface for M12 Critic claim checks, challenge verification, and approval gate."""

    async def check_claims(
        self, request: ClaimCheckRequest, *, timeout_s: float | None = None
    ) -> ClaimCheckResponse:
        ...

    async def review_challenges(
        self, request: ChallengeCheckRequest, *, timeout_s: float | None = None
    ) -> ChallengeCheckResponse:
        ...

    async def check_approval(
        self, request: ApprovalCheckRequest, *, timeout_s: float | None = None
    ) -> ApprovalCheckResponse:
        ...


@runtime_checkable
class M13Client(Protocol):
    """Interface for emitting TraceRecords to M13 AgenticOps."""

    async def trace(self, record: TraceRecord, *, timeout_s: float | None = None) -> None:
        ...


@runtime_checkable
class IdeationModelClient(Protocol):
    """Primary model client for Ideator, Gap Analyst, and Skeptic."""

    async def generate(
        self,
        prompt: PromptSpec,
        payload: dict[str, Any],
        *,
        timeout_s: float | None = None,
    ) -> str | dict[str, Any]:
        ...


@runtime_checkable
class FallbackModelClient(Protocol):
    """Secondary fallback model client invoked after primary retry fails."""

    async def generate(
        self,
        prompt: PromptSpec,
        payload: dict[str, Any],
        *,
        timeout_s: float | None = None,
    ) -> str | dict[str, Any]:
        ...
