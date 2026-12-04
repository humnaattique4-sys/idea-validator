"""Replay CLI: re-run a stored run from its JSONL using recorded tool results."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from libs.schemas import TraceRecord


def replay_run(run_id: str, traces_dir: Path = Path("traces")) -> dict[str, Any]:
    """Load traces/<run_id>.jsonl and replay steps deterministically from recorded outputs."""
    safe_id = "".join(ch for ch in run_id if ch.isalnum() or ch in ("-", "_"))
    path = traces_dir / f"{safe_id}.jsonl"
    if not path.exists():
        raise FileNotFoundError(f"No trace file found at {path}")

    lines = [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    records = sorted(
        (TraceRecord.model_validate_json(ln) for ln in lines),
        key=lambda r: r.step_id,
    )

    replayed_steps: list[dict[str, Any]] = []
    recorded_tool_cache: dict[str, Any] = {}
    for rec in records:
        if rec.kind == "tool_call" and rec.tool:
            cache_key = f"{rec.tool}:{json.dumps(rec.input, sort_keys=True, default=str)}"
            recorded_tool_cache[cache_key] = rec.output
        replayed_steps.append(
            {
                "step_id": rec.step_id,
                "agent": rec.agent,
                "kind": rec.kind,
                "tool": rec.tool,
                "used_recorded_output": rec.kind == "tool_call",
                "output": rec.output,
                "error": rec.error,
            }
        )

    return {
        "run_id": run_id,
        "steps_replayed": len(replayed_steps),
        "tool_outputs_reused": len(recorded_tool_cache),
        "total_cost_usd": round(sum(r.cost_usd for r in records), 6),
        "total_latency_ms": round(sum(r.latency_ms for r in records), 2),
        "steps": replayed_steps,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Replay a traced run from JSONL.")
    parser.add_argument("--run-id", required=True, help="Run ID (e.g. run_90)")
    parser.add_argument("--traces-dir", default="traces", help="Directory containing *.jsonl")
    args = parser.parse_args(argv)

    summary = replay_run(args.run_id, Path(args.traces_dir))
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
