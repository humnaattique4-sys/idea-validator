"""Client protocols and transport errors for M6 Knowledge Base and M13 AgenticOps."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from shared.schemas import IdeaCard, TraceRecord


class AnalystClientTimeoutError(TimeoutError):
    """Raised when an M6 or M13 call exceeds its timeout."""


class AnalystClientTransportError(RuntimeError):
    """Raised when an M6 or M13 call fails transport/HTTP."""


@runtime_checkable
class M6Client(Protocol):
    """Interface for fetching IdeaCards from M6 Knowledge Base."""

    async def fetch_cards(
        self,
        query: str = "*",
        filters: dict[str, Any] | None = None,
        *,
        timeout_s: float | None = None,
    ) -> list[IdeaCard]:
        """Fetch IdeaCards matching optional query and filters."""
        ...


@runtime_checkable
class M13Client(Protocol):
    """Interface for emitting TraceRecords to M13 AgenticOps (POST /trace)."""

    async def trace(
        self,
        record: TraceRecord,
        *,
        timeout_s: float | None = None,
    ) -> None:
        """Emit a single TraceRecord."""
        ...
