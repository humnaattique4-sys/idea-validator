"""User-input guardrail rail for idea text and clarifying answers."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from services.critic.src.clients import M13Client
from services.critic.src.repositories import CriticConfig, MetricsRepository
from shared.guardrails.sanitizer import sanitize_text
from shared.schemas import InputRailRequest, InputRailResponse, TraceRecord

logger = logging.getLogger(__name__)


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


class InputRailService:
    """Enforces empty, oversize, and prompt-injection checks on user inputs."""

    def __init__(
        self,
        *,
        config: CriticConfig,
        metrics: MetricsRepository,
        m13: M13Client,
    ) -> None:
        self._config = config
        self._metrics = metrics
        self._m13 = m13

    async def check_input(self, request: InputRailRequest) -> InputRailResponse:
        """Validate user input and return HTTP-200 structured rail decision."""
        stripped = request.text.strip()
        rail = self._config.input_rail

        if len(stripped) < rail.min_chars:
            self._metrics.inc("critic_input_rejections_total")
            resp = InputRailResponse(
                run_id=request.run_id,
                allowed=False,
                action="reject",
                sanitized_text="",
                reason=f"Empty {request.input_type}: at least {rail.min_chars} character required",
                flags=["empty_input"],
            )
            await self._emit_decision(request, resp)
            return resp

        max_chars = (
            rail.max_idea_chars if request.input_type == "idea_text" else rail.max_answer_chars
        )
        if len(request.text) > max_chars:
            self._metrics.inc("critic_input_rejections_total")
            resp = InputRailResponse(
                run_id=request.run_id,
                allowed=False,
                action="reject",
                sanitized_text=request.text[:max_chars],
                reason=(
                    f"Oversize {request.input_type}: {len(request.text)} chars exceeds "
                    f"limit {max_chars}"
                ),
                flags=["oversize_input"],
            )
            await self._emit_decision(request, resp)
            return resp

        cleaned, flags = sanitize_text(request.text, strip_instructions=True)
        if flags:
            self._metrics.inc("critic_blocked_injections_total", len(flags))
            if rail.injection_action == "reject":
                self._metrics.inc("critic_input_rejections_total")
                resp = InputRailResponse(
                    run_id=request.run_id,
                    allowed=False,
                    action="reject",
                    sanitized_text=cleaned,
                    reason=f"Prompt-injection attempt rejected ({', '.join(flags)})",
                    flags=flags,
                )
            else:
                resp = InputRailResponse(
                    run_id=request.run_id,
                    allowed=True,
                    action="sanitize",
                    sanitized_text=cleaned,
                    reason=f"Prompt-injection attempt sanitized ({', '.join(flags)})",
                    flags=flags,
                )
            await self._emit_decision(request, resp)
            return resp

        resp = InputRailResponse(
            run_id=request.run_id,
            allowed=True,
            action="allow",
            sanitized_text=stripped,
            reason="Input passed guardrails",
            flags=[],
        )
        await self._emit_decision(request, resp)
        return resp

    async def _emit_decision(
        self, request: InputRailRequest, response: InputRailResponse
    ) -> None:
        record = TraceRecord(
            run_id=request.run_id,
            step_id=1,
            parent_step=None,
            agent="critic_input_rail",
            kind="decision",
            input={"input_type": request.input_type, "length": len(request.text)},
            output=response.model_dump(mode="json"),
            error=None if response.allowed else response.reason,
            ts=_utc_now_iso(),
        )
        try:
            await self._m13.trace(record, timeout_s=self._config.clients.m13.timeout_s)
        except Exception as exc:  # pragma: no cover
            logger.warning("Failed to emit input-rail trace: %s", exc)
