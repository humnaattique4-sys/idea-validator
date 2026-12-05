"""Client protocols and shared transport exceptions for M9 Validation Agents."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from rubrics.loader import RubricSpec
from shared.schemas import EvidenceItem, IdeaCard, StudentProfile, TraceRecord


class ClientTimeoutError(TimeoutError):
    """Raised when a downstream service call exceeds its configured timeout."""


class ClientTransportError(RuntimeError):
    """Raised when a downstream service returns an unexpected transport/HTTP error."""


@runtime_checkable
class M6Client(Protocol):
    """Interface for M6 Knowledge Base search (Guide Section 3: POST /search)."""

    async def search(
        self,
        query: str,
        filters: dict[str, Any] | None = None,
        *,
        timeout_s: float | None = None,
    ) -> list[EvidenceItem]:
        """Search the knowledge base and return ranked EvidenceItem citations."""
        ...


@runtime_checkable
class M10Client(Protocol):
    """Interface for M10 fine-tuned scoring model (Guide Section 3: POST /score)."""

    async def score(
        self,
        rubric: RubricSpec,
        idea: IdeaCard,
        evidence: list[EvidenceItem],
        *,
        features: dict[str, Any] | None = None,
        profile: StudentProfile | None = None,
        prompt_context: str | None = None,
        timeout_s: float | None = None,
    ) -> str | dict[str, Any]:
        """Score a dimension given rubric, idea, evidence, and computed features."""
        ...


@runtime_checkable
class HostedModelClient(Protocol):
    """Fallback hosted model client used when M10 fails validation or times out."""

    async def score(
        self,
        rubric: RubricSpec,
        idea: IdeaCard,
        evidence: list[EvidenceItem],
        *,
        features: dict[str, Any] | None = None,
        profile: StudentProfile | None = None,
        prompt_context: str | None = None,
        timeout_s: float | None = None,
    ) -> str | dict[str, Any]:
        """Fallback score call returning dimension score JSON."""
        ...


@runtime_checkable
class M13Client(Protocol):
    """Interface for M13 AgenticOps tracing (Guide Section 3: POST /trace)."""

    async def trace(
        self,
        record: TraceRecord,
        *,
        timeout_s: float | None = None,
    ) -> None:
        """Emit a single TraceRecord for a tool call, model call, or decision."""
        ...
