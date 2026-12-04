"""Thread-safe Prometheus counter store for M8 Idea Generator agents."""

from __future__ import annotations

from threading import Lock


class MetricsRepository:
    """Tracks ideation runs, proposals, drops, duplicates, fallbacks, and budget stops."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._counters: dict[str, int] = {
            "ideation_runs_total": 0,
            "ideation_ideas_proposed_total": 0,
            "ideation_ideas_survived_total": 0,
            "ideation_ideas_dropped_total": 0,
            "ideation_duplicates_rejected_total": 0,
            "ideation_budget_stops_total": 0,
            "ideation_model_fallbacks_total": 0,
            "ideation_blocked_injections_total": 0,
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
        """Render all counters in Prometheus 0.0.4 text format."""
        help_text = {
            "ideation_runs_total": "Total POST /generate runs completed.",
            "ideation_ideas_proposed_total": "Total candidate ideas proposed by Ideator.",
            "ideation_ideas_survived_total": "Total ideas surviving debate rounds.",
            "ideation_ideas_dropped_total": "Total ideas dropped by guardrails or Skeptic.",
            "ideation_duplicates_rejected_total": "Total ideas dropped as duplicate products.",
            "ideation_budget_stops_total": "Total runs stopped at M12 budget approval gate.",
            "ideation_model_fallbacks_total": "Total agent calls that fell back after retry.",
            "ideation_blocked_injections_total": "Total poisoned evidence injections stripped.",
        }
        with self._lock:
            snap = dict(self._counters)
        lines: list[str] = []
        for name, val in snap.items():
            lines.append(f"# HELP {name} {help_text.get(name, name)}")
            lines.append(f"# TYPE {name} counter")
            lines.append(f"{name} {val}")
        return "\n".join(lines) + "\n"
