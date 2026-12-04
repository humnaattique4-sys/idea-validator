"""Deterministic mocks for CriticJudgeClient and M13Client."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from shared.schemas import TraceRecord

JudgeOutcome = str | dict[str, Any] | Exception


class MockCriticJudgeClient:
    """Scriptable mock judge client simulating invalid JSON, timeouts, or downgrades."""

    def __init__(
        self,
        outcomes: list[JudgeOutcome] | None = None,
        default_supported: bool = True,
        default_reason: str = "Mock judge confirmed evidence support.",
        handler: Callable[[str, str, list[str]], JudgeOutcome] | None = None,
    ) -> None:
        self._outcomes = list(outcomes) if outcomes else []
        self._default_supported = default_supported
        self._default_reason = default_reason
        self._handler = handler
        self.calls: list[dict[str, Any]] = []

    async def verify_claim(
        self,
        claim: str,
        evidence_prompt_block: str,
        evidence_ids: list[str],
        *,
        timeout_s: float | None = None,
    ) -> str | dict[str, Any]:
        del timeout_s
        self.calls.append(
            {
                "claim": claim,
                "evidence_prompt_block": evidence_prompt_block,
                "evidence_ids": list(evidence_ids),
            }
        )
        if self._handler is not None:
            result = self._handler(claim, evidence_prompt_block, evidence_ids)
            if isinstance(result, Exception):
                raise result
            return result

        if self._outcomes:
            result = self._outcomes.pop(0)
            if isinstance(result, Exception):
                raise result
            return result

        return {"supported": self._default_supported, "reason": self._default_reason}


class MockM13Client:
    """In-memory M13 trace collector for verifying M12 TraceRecord output."""

    def __init__(self, fail_with: Exception | None = None) -> None:
        self._fail_with = fail_with
        self.records: list[TraceRecord] = []

    async def trace(
        self,
        record: TraceRecord,
        *,
        timeout_s: float | None = None,
    ) -> None:
        del timeout_s
        if self._fail_with is not None:
            raise self._fail_with
        self.records.append(TraceRecord.model_validate(record.model_dump()))
