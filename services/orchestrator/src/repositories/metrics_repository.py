"""Thread-safe Prometheus counter repository for M3 Orchestrator."""

from __future__ import annotations

from threading import Lock


class MetricsRepository:
    """Tracks orchestrated Validate runs, abstentions, budget pauses, and step re-runs."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._counters: dict[str, int] = {
            "orchestrator_runs_total": 0,
            "orchestrator_completed_total": 0,
            "orchestrator_insufficient_evidence_total": 0,
            "orchestrator_budget_pauses_total": 0,
            "orchestrator_approvals_granted_total": 0,
            "orchestrator_approvals_declined_total": 0,
            "orchestrator_clarifying_questions_total": 0,
            "orchestrator_step_retries_total": 0,
            "orchestrator_step_timeouts_total": 0,
            "orchestrator_challenges_total": 0,
            "orchestrator_whatif_reruns_total": 0,
        }

    def inc(self, name: str, amount: int = 1) -> None:
        if amount <= 0:
            return
        with self._lock:
            self._counters[name] = self._counters.get(name, 0) + amount

    def get(self, name: str) -> int:
        with self._lock:
            return self._counters.get(name, 0)

    def render_prometheus(self) -> str:
        """Render all metrics in Prometheus 0.0.4 text format."""
        help_text = {
            "orchestrator_runs_total": "Total Validate workflow runs started.",
            "orchestrator_completed_total": "Total Validate runs reaching terminal card.",
            "orchestrator_insufficient_evidence_total": (
                "Total runs ending in INSUFFICIENT_EVIDENCE."
            ),
            "orchestrator_budget_pauses_total": "Total U4 budget pauses emitted.",
            "orchestrator_approvals_granted_total": "Total U4 budget approvals granted.",
            "orchestrator_approvals_declined_total": "Total U4 budget approvals declined.",
            "orchestrator_clarifying_questions_total": "Total U5 clarifying questions emitted.",
            "orchestrator_step_retries_total": "Total workflow step retry attempts.",
            "orchestrator_step_timeouts_total": "Total workflow step timeouts.",
            "orchestrator_challenges_total": "Total U8 challenge updates processed.",
            "orchestrator_whatif_reruns_total": "Total U7 what-if version updates processed.",
        }
        with self._lock:
            snap = dict(self._counters)
        lines: list[str] = []
        for name, val in snap.items():
            lines.append(f"# HELP {name} {help_text.get(name, name)}")
            lines.append(f"# TYPE {name} counter")
            lines.append(f"{name} {val}")
        return "\n".join(lines) + "\n"
