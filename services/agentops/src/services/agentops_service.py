"""Business logic for M13 AgenticOps: tracing, budgets, registry, and metrics."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

import yaml

from libs.schemas import RunTraceResponse, TraceCreateResponse, TraceRecord
from services.agentops.src.config import BudgetCaps
from services.agentops.src.repositories import TraceRepository

_PAGE_TOOLS = {"fetch", "web_fetch", "search_kb", "m5_fetch"}


class AgentOpsService:
    """Coordinates trace persistence, budget checks, prompt/rubric registry, and metrics."""

    def __init__(
        self,
        repo: TraceRepository,
        budgets: BudgetCaps,
        prompts_dir: Path,
        rubrics_dir: Path,
    ) -> None:
        self._repo = repo
        self._budgets = budgets
        self._prompts_dir = prompts_dir
        self._rubrics_dir = rubrics_dir
        self._approvals_total = 0
        self._blocked_injections_total = 0

    def record_trace(self, record: TraceRecord) -> TraceCreateResponse:
        self._repo.append_trace(record)
        return TraceCreateResponse(run_id=record.run_id, step_id=record.step_id)

    def get_run_trace(self, run_id: str) -> RunTraceResponse | None:
        records = self._repo.read_traces(run_id)
        if not records:
            return None
        return RunTraceResponse(
            run_id=run_id,
            records=records,
            total_cost_usd=sum(r.cost_usd for r in records),
            total_tokens_in=sum(r.tokens_in for r in records),
            total_tokens_out=sum(r.tokens_out for r in records),
            total_latency_ms=sum(r.latency_ms for r in records),
        )

    def get_budget(self, run_id: str) -> dict[str, Any]:
        records = self._repo.read_traces(run_id)
        spent_cost = sum(r.cost_usd for r in records)
        spent_steps = len(records)
        spent_tokens = sum(r.tokens_in + r.tokens_out for r in records)
        spent_pages = sum(
            1 for r in records if r.kind == "tool_call" and (r.tool or "") in _PAGE_TOOLS
        )
        over_budget = (
            spent_cost >= self._budgets.max_cost_usd
            or spent_steps >= self._budgets.max_steps
            or spent_tokens >= self._budgets.max_tokens
            or spent_pages >= self._budgets.max_pages
        )
        return {
            "run_id": run_id,
            "spent": {
                "cost_usd": round(spent_cost, 6),
                "steps": spent_steps,
                "tokens": spent_tokens,
                "pages": spent_pages,
            },
            "cap": {
                "max_cost_usd": self._budgets.max_cost_usd,
                "max_steps": self._budgets.max_steps,
                "max_tokens": self._budgets.max_tokens,
                "max_pages": self._budgets.max_pages,
            },
            "remaining": {
                "cost_usd": round(max(0.0, self._budgets.max_cost_usd - spent_cost), 6),
                "steps": max(0, self._budgets.max_steps - spent_steps),
                "tokens": max(0, self._budgets.max_tokens - spent_tokens),
                "pages": max(0, self._budgets.max_pages - spent_pages),
            },
            "over_budget": over_budget,
        }

    def list_registry(self) -> dict[str, list[dict[str, Any]]]:
        return {
            "prompts": self._scan_dir(self._prompts_dir, kind="prompt"),
            "rubrics": self._scan_dir(self._rubrics_dir, kind="rubric"),
        }

    def record_event_counter(self, *, approvals: int = 0, blocked_injections: int = 0) -> None:
        self._approvals_total += approvals
        self._blocked_injections_total += blocked_injections

    def render_prometheus_metrics(self) -> str:
        records = self._repo.list_all_traces()
        runs: dict[str, float] = defaultdict(float)
        agent_latencies: dict[str, list[float]] = defaultdict(list)
        cache_hits = 0
        fallbacks = 0

        for r in records:
            runs[r.run_id] += r.cost_usd
            agent_latencies[r.agent].append(r.latency_ms)
            if r.cache_hit:
                cache_hits += 1
            if r.fallback:
                fallbacks += 1

        avg_cost_per_verdict = (sum(runs.values()) / len(runs)) if runs else 0.0
        cache_hit_rate = (cache_hits / len(records)) if records else 0.0

        lines = [
            "# HELP agentops_cost_per_verdict_usd Average cost in USD per traced run",
            "# TYPE agentops_cost_per_verdict_usd gauge",
            f"agentops_cost_per_verdict_usd {avg_cost_per_verdict:.6f}",
            "# HELP agentops_cache_hit_rate Fraction of traced steps with cache_hit=true",
            "# TYPE agentops_cache_hit_rate gauge",
            f"agentops_cache_hit_rate {cache_hit_rate:.4f}",
            "# HELP agentops_fallbacks_total Total model/tool fallback events",
            "# TYPE agentops_fallbacks_total counter",
            f"agentops_fallbacks_total {fallbacks}",
            "# HELP agentops_approvals_total Total human approval prompts/decisions",
            "# TYPE agentops_approvals_total counter",
            f"agentops_approvals_total {self._approvals_total}",
            "# HELP agentops_blocked_injections_total Total blocked prompt injections",
            "# TYPE agentops_blocked_injections_total counter",
            f"agentops_blocked_injections_total {self._blocked_injections_total}",
            "# HELP agentops_agent_latency_ms_avg Average latency in ms per agent",
            "# TYPE agentops_agent_latency_ms_avg gauge",
        ]
        for agent, lats in sorted(agent_latencies.items()):
            avg_lat = sum(lats) / len(lats)
            lines.append(f'agentops_agent_latency_ms_avg{{agent="{agent}"}} {avg_lat:.2f}')
        return "\n".join(lines) + "\n"

    @staticmethod
    def _scan_dir(base_dir: Path, *, kind: str) -> list[dict[str, Any]]:
        if not base_dir.exists():
            return []
        entries: list[dict[str, Any]] = []
        for path in sorted(base_dir.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in {".yaml", ".yml", ".json", ".md"}:
                continue
            version: Any = None
            name = path.stem
            if path.suffix.lower() in {".yaml", ".yml"}:
                try:
                    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
                    if isinstance(loaded, dict):
                        version = loaded.get("version")
                        name = str(
                            loaded.get("dimension") or loaded.get("agent") or path.stem
                        )
                except yaml.YAMLError:
                    version = None
            entries.append(
                {
                    "kind": kind,
                    "name": name,
                    "file": str(path.as_posix()),
                    "version": version,
                }
            )
        return entries
