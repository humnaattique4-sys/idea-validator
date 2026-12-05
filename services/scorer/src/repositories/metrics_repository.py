"""Thread-safe Prometheus counter store for M10 Scoring Model service."""

from __future__ import annotations

from threading import Lock


class MetricsRepository:
    """Tracks /score requests, local retries, hosted fallbacks, and errors."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._counters: dict[str, int] = {
            "scorer_requests_total": 0,
            "scorer_retries_total": 0,
            "scorer_fallbacks_total": 0,
            "scorer_errors_total": 0,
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
        help_text = {
            "scorer_requests_total": "Total POST /score requests handled by M10.",
            "scorer_retries_total": "Total local scorer JSON/schema retries.",
            "scorer_fallbacks_total": "Total hosted fallback invocations after local retry cap.",
            "scorer_errors_total": "Total unrecoverable M10 scoring failures.",
        }
        with self._lock:
            snap = dict(self._counters)
        lines: list[str] = []
        for name, val in snap.items():
            lines.append(f"# HELP {name} {help_text.get(name, name)}")
            lines.append(f"# TYPE {name} counter")
            lines.append(f"{name} {val}")
        return "\n".join(lines) + "\n"
