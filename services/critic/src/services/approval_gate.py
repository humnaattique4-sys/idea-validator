"""Budget approval gate (U4) reading ConfigMap budget caps."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from services.critic.src.clients import M13Client
from services.critic.src.repositories import CriticConfig, MetricsRepository
from shared.schemas import ApprovalCheckRequest, ApprovalCheckResponse, BudgetConfig, TraceRecord

logger = logging.getLogger(__name__)


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


class ApprovalGateService:
    """Enforces cost, step, token, and page caps before going over budget."""

    def __init__(
        self,
        *,
        config: CriticConfig,
        default_budget: BudgetConfig,
        metrics: MetricsRepository,
        m13: M13Client,
    ) -> None:
        self._config = config
        self._default_budget = default_budget
        self._metrics = metrics
        self._m13 = m13

    async def check_approval(self, request: ApprovalCheckRequest) -> ApprovalCheckResponse:
        """Return 'allow' when projected usage <= max, or 'require_approval' when > max."""
        budget = request.budget or self._default_budget
        projected_cost = round(request.current_cost_usd + request.estimated_next_cost_usd, 6)
        projected_steps = request.current_steps + request.estimated_next_steps
        projected_tokens = request.current_tokens + request.estimated_next_tokens
        projected_pages = request.current_pages + request.estimated_next_pages

        exceeded: list[str] = []
        if projected_cost > budget.max_cost_usd:
            exceeded.append(
                f"cost_usd ({projected_cost:.4f} > {budget.max_cost_usd:.4f})"
            )
        if projected_steps > budget.max_steps:
            exceeded.append(f"steps ({projected_steps} > {budget.max_steps})")
        if projected_tokens > budget.max_tokens:
            exceeded.append(f"tokens ({projected_tokens} > {budget.max_tokens})")
        if projected_pages > budget.max_pages:
            exceeded.append(f"pages ({projected_pages} > {budget.max_pages})")

        if exceeded:
            self._metrics.inc("critic_approval_blocks_total")
            response = ApprovalCheckResponse(
                run_id=request.run_id,
                decision="require_approval",
                current_cost_usd=request.current_cost_usd,
                estimated_next_cost_usd=request.estimated_next_cost_usd,
                projected_cost_usd=projected_cost,
                budget_limit_cost_usd=budget.max_cost_usd,
                exceeded_limits=exceeded,
                reason=(
                    f"Approval required: projected cost ${projected_cost:.4f} "
                    f"(current ${request.current_cost_usd:.4f} + next "
                    f"${request.estimated_next_cost_usd:.4f}) exceeds budget cap(s): "
                    + ", ".join(exceeded)
                ),
            )
        else:
            response = ApprovalCheckResponse(
                run_id=request.run_id,
                decision="allow",
                current_cost_usd=request.current_cost_usd,
                estimated_next_cost_usd=request.estimated_next_cost_usd,
                projected_cost_usd=projected_cost,
                budget_limit_cost_usd=budget.max_cost_usd,
                exceeded_limits=[],
                reason=(
                    f"Within budget: projected cost ${projected_cost:.4f} <= "
                    f"${budget.max_cost_usd:.4f}, steps {projected_steps} <= {budget.max_steps}, "
                    f"tokens {projected_tokens} <= {budget.max_tokens}, "
                    f"pages {projected_pages} <= {budget.max_pages}"
                ),
            )

        await self._emit_decision(request, response)
        return response

    async def _emit_decision(
        self, request: ApprovalCheckRequest, response: ApprovalCheckResponse
    ) -> None:
        record = TraceRecord(
            run_id=request.run_id,
            step_id=1,
            parent_step=None,
            agent="critic_approval_gate",
            kind="decision",
            input={
                "current_cost_usd": request.current_cost_usd,
                "estimated_next_cost_usd": request.estimated_next_cost_usd,
                "current_steps": request.current_steps,
                "current_tokens": request.current_tokens,
                "current_pages": request.current_pages,
            },
            output=response.model_dump(mode="json"),
            cost_usd=request.current_cost_usd,
            error=response.reason if response.decision == "require_approval" else None,
            ts=_utc_now_iso(),
        )
        try:
            await self._m13.trace(record, timeout_s=self._config.clients.m13.timeout_s)
        except Exception as exc:  # pragma: no cover
            logger.warning("Failed to emit approval-gate trace: %s", exc)
