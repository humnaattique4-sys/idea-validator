"""Thread-safe Prometheus counter store for M12 Critic and Guardrails."""

from __future__ import annotations

from threading import Lock


class MetricsRepository:
    """Tracks blocked injections, judge failures, and guardrail actions."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._counters: dict[str, int] = {
            "critic_blocked_injections_total": 0,
            "judge_failures_total": 0,
            "critic_checks_total": 0,
            "critic_unsupported_claims_total": 0,
            "critic_input_rejections_total": 0,
            "critic_approval_blocks_total": 0,
        }

    def inc(self, metric_name: str, amount: int = 1) -> None:
        if amount <= 0:
            return
        with self._lock:
            self._counters[metric_name] = self._counters.get(metric_name, 0) + amount

    def get(self, metric_name: str) -> int:
        with self._lock:
            return self._counters.get(metric_name, 0)

    def snapshot(self) -> dict[str, int]:
        with self._lock:
            return dict(self._counters)

    def render_prometheus(self) -> str:
        """Render all counters in Prometheus text exposition format (0.0.4)."""
        help_text = {
            "critic_blocked_injections_total": (
                "Total prompt-injection attempts detected or blocked in evidence or user input."
            ),
            "judge_failures_total": (
                "Total optional critic judge calls failing schema/JSON validation or timing out."
            ),
            "critic_checks_total": "Total claims evaluated by M12 claim checker.",
            "critic_unsupported_claims_total": "Total claims marked unsupported by M12.",
            "critic_input_rejections_total": "Total user inputs rejected by M12 input rail.",
            "critic_approval_blocks_total": (
                "Total runs requiring user approval at the M12 budget gate."
            ),
        }
        snap = self.snapshot()
        lines: list[str] = []
        for name, value in snap.items():
            lines.append(f"# HELP {name} {help_text.get(name, name)}")
            lines.append(f"# TYPE {name} counter")
            lines.append(f"{name} {value}")
        return "\n".join(lines) + "\n"
