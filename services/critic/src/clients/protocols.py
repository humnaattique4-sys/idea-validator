"""Client protocols and transport errors for M12 Critic Judge and M13 AgenticOps."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from shared.schemas import TraceRecord


class CriticClientTimeoutError(TimeoutError):
    """Raised when an external judge or M13 call exceeds its timeout."""


class CriticClientTransportError(RuntimeError):
    """Raised when an external judge or M13 call fails transport/HTTP."""


@runtime_checkable
class CriticJudgeClient(Protocol):
    """Optional model judge used only to confirm or downgrade deterministic support."""

    async def verify_claim(
        self,
        claim: str,
        evidence_prompt_block: str,
        evidence_ids: list[str],
        *,
        timeout_s: float | None = None,
    ) -> str | dict[str, Any]:
        """Return JSON {'supported': bool, 'reason': str, ...}."""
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
        """Send a TraceRecord to M13."""
        ...
