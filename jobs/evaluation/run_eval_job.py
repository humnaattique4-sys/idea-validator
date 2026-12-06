"""Evaluation harness job runner writing agreement and confusion matrix to eval/results/."""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path

from eval.tune import (
    DEFAULT_CONFIG_PATH,
    DEFAULT_DATASET_PATH,
    TuningReport,
    evaluate_dataset,
    format_report,
)

DEFAULT_OUTPUT_DIR = Path("eval/results")


def render_markdown_summary(report: TuningReport) -> str:
    """Render a concise Markdown summary of the evaluation run."""
    lines = [
        "# Evaluation Harness Summary",
        "",
        f"- **Dataset:** `{report.dataset_path}`",
        f"- **Config:** `{report.config_path}`",
        f"- **Thresholds:** `T_go={report.t_go}`, `T_no={report.t_no}`, `floor={report.floor}`",
        f"- **Evaluated rows:** `{report.evaluated_rows}` (skipped placeholders: `{len(report.skipped_placeholder_ids)}`, skipped drafts: `{len(report.skipped_draft_ids)}`)",
        f"- **Agreement:** `{report.matched_rows}/{report.evaluated_rows}` (`{report.accuracy * 100:.1f}%`)",
        f"- **Critical False-GO (Human NO-GO, Engine GO):** `{report.engine_go_when_human_nogo_count}`",
        "",
        "## Confusion Matrix",
        "",
        "```text",
        format_report(report),
        "```",
        "",
    ]
    return "\n".join(lines)


def run_evaluation_job(
    *,
    dataset_path: Path = DEFAULT_DATASET_PATH,
    config_path: Path = DEFAULT_CONFIG_PATH,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
) -> tuple[Path, Path, TuningReport]:
    """Run VerdictEngine evaluation and write JSON + Markdown artifacts."""
    report = evaluate_dataset(dataset_path=dataset_path, config_path=config_path)
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "evaluation-summary.json"
    md_path = output_dir / "evaluation-summary.md"
    json_path.write_text(json.dumps(asdict(report), indent=2) + "\n", encoding="utf-8")
    md_path.write_text(render_markdown_summary(report), encoding="utf-8")
    return json_path, md_path, report


def build_parser() -> argparse.ArgumentParser:
    """Build CLI parser for the evaluation job."""
    parser = argparse.ArgumentParser(description="Run Idea Validator offline evaluation harness.")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET_PATH)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for the evaluation Kubernetes Job."""
    args = build_parser().parse_args(argv)
    json_path, md_path, report = run_evaluation_job(
        dataset_path=args.dataset,
        config_path=args.config,
        output_dir=args.output_dir,
    )
    print(f"Wrote {json_path} and {md_path} (evaluated={report.evaluated_rows}, agreed={report.matched_rows})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
