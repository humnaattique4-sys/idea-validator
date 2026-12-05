"""Thread-safe Prometheus counter store for M7 Niche and Trend Analyst."""

from __future__ import annotations

from threading import Lock


class MetricsRepository:
    """Tracks M7 analysis runs, clustered niches, gaps, and trend queries."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._counters: dict[str, int] = {
            "analyst_runs_total": 0,
            "analyst_cards_clustered_total": 0,
            "analyst_niches_total": 0,
            "analyst_gaps_total": 0,
            "analyst_trend_queries_total": 0,
            "analyst_m6_errors_total": 0,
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
        """Expose counters in Prometheus 0.0.4 text format."""
        help_text = {
            "analyst_runs_total": "Total POST /analyze executions completed.",
            "analyst_cards_clustered_total": "Total IdeaCards clustered by M7.",
            "analyst_niches_total": "Total niches emitted across M7 runs.",
            "analyst_gaps_total": "Total niche gaps emitted across M7 runs.",
            "analyst_trend_queries_total": "Total POST /trend-growth lookups served.",
            "analyst_m6_errors_total": "Total M6 card fetch failures in M7.",
        }
        with self._lock:
            snap = dict(self._counters)
        lines: list[str] = []
        for name, val in snap.items():
            lines.append(f"# HELP {name} {help_text.get(name, name)}")
            lines.append(f"# TYPE {name} counter")
            lines.append(f"{name} {val}")
        return "\n".join(lines) + "\n"
