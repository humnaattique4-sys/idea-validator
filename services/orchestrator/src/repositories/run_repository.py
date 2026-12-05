"""In-memory run state store and live progress SSE event buffer keyed by run_id."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from threading import Lock
from typing import Any

from shared.schemas import (
    AbstainResult,
    ChallengeObjection,
    DimensionName,
    DimensionScore,
    EvidenceItem,
    IdeaCard,
    ProgressEvent,
    ProgressEventType,
    RunSnapshot,
    SpendSnapshot,
    StudentProfile,
    TrendGrowthResponse,
    ValidateRequest,
    ValidateStep,
)


def utc_now_iso() -> str:
    """Return current UTC ISO-8601 timestamp with Z suffix."""
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


@dataclass
class MutableRunContext:
    """Internal mutable state of a Validate workflow run stored in M3."""

    snapshot: RunSnapshot
    request: ValidateRequest
    active_profile: StudentProfile
    estimated_hours: float | None
    clarifying_answers: dict[str, str] = field(default_factory=dict)
    questions_asked: int = 0
    approved_step_once: ValidateStep | None = None
    m6_evidence: list[EvidenceItem] = field(default_factory=list)
    m6_cards: list[IdeaCard] = field(default_factory=list)
    trend: TrendGrowthResponse | None = None
    scores_by_dim: dict[DimensionName, DimensionScore] = field(default_factory=dict)
    abstains: list[AbstainResult] = field(default_factory=list)
    step_hashes: dict[str, str] = field(default_factory=dict)
    accepted_challenges: list[ChallengeObjection] = field(default_factory=list)
    step_counter: int = 1
    next_event_id: int = 1
    events: list[ProgressEvent] = field(default_factory=list)
    subscribers: list[asyncio.Queue[ProgressEvent | None]] = field(default_factory=list)


class RunRepository:
    """Thread-safe repository storing run snapshots, artifacts, versions, and SSE streams."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._runs: dict[str, MutableRunContext] = {}

    def create(self, ctx: MutableRunContext) -> MutableRunContext:
        with self._lock:
            self._runs[ctx.snapshot.run_id] = ctx
            return ctx

    def get(self, run_id: str) -> MutableRunContext | None:
        with self._lock:
            return self._runs.get(run_id)

    def get_snapshot(self, run_id: str) -> RunSnapshot | None:
        with self._lock:
            ctx = self._runs.get(run_id)
            if ctx is None:
                return None
            return ctx.snapshot.model_copy(deep=True)

    def save(self, ctx: MutableRunContext) -> None:
        with self._lock:
            self._runs[ctx.snapshot.run_id] = ctx

    def append_event(
        self,
        run_id: str,
        *,
        event_type: ProgressEventType,
        step: ValidateStep | None,
        message: str,
        spend: SpendSnapshot,
        agent: str | None = None,
        tool: str | None = None,
        data: dict[str, Any] | None = None,
    ) -> ProgressEvent:
        """Append a live ProgressEvent and notify any attached SSE subscribers."""
        with self._lock:
            ctx = self._runs[run_id]
            event = ProgressEvent(
                event_id=ctx.next_event_id,
                run_id=run_id,
                event_type=event_type,
                step=step,
                agent=agent,
                tool=tool,
                message=message,
                spend=spend.model_copy(deep=True),
                data=dict(data or {}),
                ts=utc_now_iso(),
            )
            ctx.next_event_id += 1
            ctx.events.append(event)
            for queue in list(ctx.subscribers):
                queue.put_nowait(event)
            return event

    def close_subscribers(self, run_id: str) -> None:
        """Signal end-of-stream to current SSE subscribers."""
        with self._lock:
            ctx = self._runs.get(run_id)
            if ctx is None:
                return
            for queue in list(ctx.subscribers):
                queue.put_nowait(None)

    def list_events(self, run_id: str) -> list[ProgressEvent]:
        """Return buffered ProgressEvents for a run."""
        with self._lock:
            ctx = self._runs.get(run_id)
            if ctx is None:
                return []
            return [e.model_copy(deep=True) for e in ctx.events]

    async def stream_events(
        self, run_id: str, *, follow: bool = False
    ) -> AsyncIterator[ProgressEvent]:
        """Yield historical ProgressEvents and optionally tail live events until terminal/done."""
        queue: asyncio.Queue[ProgressEvent | None] = asyncio.Queue()
        with self._lock:
            ctx = self._runs.get(run_id)
            if ctx is None:
                return
            buffered = [e.model_copy(deep=True) for e in ctx.events]
            is_terminal_or_paused = ctx.snapshot.status.value in {
                "completed",
                "declined",
                "insufficient_evidence",
                "failed",
                "awaiting_answer",
                "awaiting_approval",
            }
            if follow and not is_terminal_or_paused:
                ctx.subscribers.append(queue)

        for event in buffered:
            yield event

        if not follow or is_terminal_or_paused:
            return

        try:
            while True:
                item = await queue.get()
                if item is None:
                    break
                yield item
                if item.event_type == "done":
                    break
        finally:
            with self._lock:
                ctx_now = self._runs.get(run_id)
                if ctx_now is not None and queue in ctx_now.subscribers:
                    ctx_now.subscribers.remove(queue)
