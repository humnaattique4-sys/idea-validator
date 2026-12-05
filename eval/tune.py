"""Read-only M11 threshold tuning and confusion-matrix evaluation script (Guide Section 10)."""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

from eval.labelled.schema import LabelledDataset, LabelledIdeaRow
from services.verdict.src.repositories import ConfigRepository, VerdictEngineConfig
from services.verdict.src.services import VerdictEngine
from shared.schemas import VerdictConfigOverride, VerdictLabel

VERDICT_LABELS: tuple[VerdictLabel, ...] = (
    "GO",
    "PIVOT",
    "NO-GO",
    "INSUFFICIENT_EVIDENCE",
)

DEFAULT_DATASET_PATH = Path(__file__).resolve().parent / "labelled" / "labelled_set.json"
DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[1] / "config" / "verdict.yaml"


@dataclass(frozen=True)
class RowEvaluation:
    """Single evaluated labelled row comparison."""

    idea_id: str
    expected: VerdictLabel
    predicted: VerdictLabel
    score: float
    stability: str
    matched: bool


@dataclass(frozen=True)
class TuningReport:
    """Confusion-matrix and error-rate summary across non-placeholder rows."""

    dataset_path: str
    config_path: str
    t_go: float
    t_no: float
    floor: float
    total_rows: int
    skipped_placeholder_ids: list[str]
    skipped_draft_ids: list[str]
    evaluated_rows: int
    matched_rows: int
    accuracy: float
    confusion_matrix: dict[str, dict[str, int]]
    engine_go_when_human_nogo_count: int
    engine_go_when_human_nogo_ids: list[str]
    details: list[RowEvaluation]


def _apply_in_memory_overrides(
    base_config: VerdictEngineConfig,
    t_go: float | None = None,
    t_no: float | None = None,
    floor: float | None = None,
) -> VerdictEngineConfig:
    """Return a modified config copy in memory; never writes to config/verdict.yaml."""
    if t_go is None and t_no is None and floor is None:
        return base_config
    effective_t_go = t_go if t_go is not None else base_config.thresholds.T_go
    effective_t_no = t_no if t_no is not None else base_config.thresholds.T_no
    override = VerdictConfigOverride(T_go=effective_t_go, T_no=effective_t_no, floor=floor)
    updated, _ = base_config.with_override(override)
    return updated


def evaluate_dataset(
    dataset_path: Path = DEFAULT_DATASET_PATH,
    config_path: Path = DEFAULT_CONFIG_PATH,
    t_go: float | None = None,
    t_no: float | None = None,
    floor: float | None = None,
) -> TuningReport:
    """Run unmodified VerdictEngine on all non-placeholder rows in dataset_path."""
    dataset = LabelledDataset.model_validate_json(dataset_path.read_text(encoding="utf-8"))
    base_config = ConfigRepository(config_path=config_path).load()
    effective_config = _apply_in_memory_overrides(base_config, t_go=t_go, t_no=t_no, floor=floor)

    skipped_ids: list[str] = []
    skipped_draft_ids: list[str] = []
    real_rows: list[LabelledIdeaRow] = []
    for row in dataset.rows:
        if row.is_placeholder():
            skipped_ids.append(row.idea_id)
        elif row.is_draft() or row.expected_verdict is None:
            skipped_draft_ids.append(row.idea_id)
        else:
            real_rows.append(row)

    matrix: dict[str, dict[str, int]] = {
        expected: {predicted: 0 for predicted in VERDICT_LABELS}
        for expected in VERDICT_LABELS
    }
    engine = VerdictEngine()
    details: list[RowEvaluation] = []
    false_go_ids: list[str] = []

    for row in real_rows:
        result = engine.evaluate(row.to_verdict_request(), effective_config)
        expected = row.expected_verdict
        assert expected is not None
        predicted = result.verdict
        matrix[expected][predicted] += 1
        if expected == "NO-GO" and predicted == "GO":
            false_go_ids.append(row.idea_id)
        details.append(
            RowEvaluation(
                idea_id=row.idea_id,
                expected=expected,
                predicted=predicted,
                score=result.score,
                stability=result.stability,
                matched=(expected == predicted),
            )
        )

    evaluated_count = len(real_rows)
    matched_count = sum(1 for item in details if item.matched)
    accuracy = (matched_count / evaluated_count) if evaluated_count > 0 else 0.0

    return TuningReport(
        dataset_path=str(dataset_path),
        config_path=str(config_path),
        t_go=effective_config.thresholds.T_go,
        t_no=effective_config.thresholds.T_no,
        floor=effective_config.thresholds.floor,
        total_rows=len(dataset.rows),
        skipped_placeholder_ids=skipped_ids,
        skipped_draft_ids=skipped_draft_ids,
        evaluated_rows=evaluated_count,
        matched_rows=matched_count,
        accuracy=round(accuracy, 4),
        confusion_matrix=matrix,
        engine_go_when_human_nogo_count=len(false_go_ids),
        engine_go_when_human_nogo_ids=false_go_ids,
        details=details,
    )


def format_report(report: TuningReport) -> str:
    """Format confusion matrix, placeholder skip info, and critical error summary."""
    lines: list[str] = []
    if report.skipped_placeholder_ids:
        skipped = ", ".join(report.skipped_placeholder_ids)
        lines.append(
            f"Skipped {len(report.skipped_placeholder_ids)} PLACEHOLDER row(s): [{skipped}]"
        )
    if report.skipped_draft_ids:
        draft_skipped = ", ".join(report.skipped_draft_ids)
        lines.append(
            f"Skipped {len(report.skipped_draft_ids)} DRAFT_FOR_REVIEW row(s): [{draft_skipped}]"
        )

    if report.evaluated_rows == 0:
        lines.append(
            "No real human-labelled rows found to evaluate. Replace PLACEHOLDER or review "
            f"DRAFT_FOR_REVIEW rows in '{report.dataset_path}' (set expected_verdict and "
            "status='LABELLED') before running tuning."
        )
        return "\n".join(lines)

    lines.append(
        f"Thresholds (in-memory only): T_go={report.t_go}, T_no={report.t_no}, floor={report.floor}"
    )
    lines.append(
        f"Evaluated {report.evaluated_rows} row(s): "
        f"{report.matched_rows}/{report.evaluated_rows} agreed ({report.accuracy * 100:.1f}%)"
    )
    lines.append("")
    lines.append("Confusion Matrix (rows = Human expected, cols = Engine predicted):")

    col_labels = list(VERDICT_LABELS)
    row_width = max(len("Human \\ Engine"), max(len(lbl) for lbl in col_labels))
    col_widths = [max(len(lbl), 5) for lbl in col_labels]

    header = "  " + "Human \\ Engine".ljust(row_width) + " | " + " | ".join(
        lbl.rjust(w) for lbl, w in zip(col_labels, col_widths, strict=True)
    )
    lines.append(header)
    lines.append("  " + "-" * (len(header) - 2))
    for expected in col_labels:
        counts = " | ".join(
            str(report.confusion_matrix[expected][pred]).rjust(w)
            for pred, w in zip(col_labels, col_widths, strict=True)
        )
        lines.append("  " + expected.ljust(row_width) + " | " + counts)

    lines.append("")
    lines.append(
        "Critical Error - Engine said GO when Human said NO-GO: "
        f"{report.engine_go_when_human_nogo_count}"
    )
    if report.engine_go_when_human_nogo_ids:
        lines.append(
            "  Affected idea_id(s): " + ", ".join(report.engine_go_when_human_nogo_ids)
        )
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    """Create CLI argument parser for M11 tuning experiments."""
    parser = argparse.ArgumentParser(
        description=(
            "Evaluate M11 VerdictEngine against the hand-labelled set. "
            "CLI overrides apply in memory only and never modify config/verdict.yaml."
        )
    )
    parser.add_argument(
        "--dataset",
        type=Path,
        default=DEFAULT_DATASET_PATH,
        help="Path to labelled dataset JSON file.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_CONFIG_PATH,
        help="Path to verdict.yaml config (read-only).",
    )
    parser.add_argument(
        "--t-go",
        type=float,
        default=None,
        help="In-memory override for T_go threshold (never writes to config file).",
    )
    parser.add_argument(
        "--t-no",
        type=float,
        default=None,
        help="In-memory override for T_no threshold (never writes to config file).",
    )
    parser.add_argument(
        "--floor",
        type=float,
        default=None,
        help="In-memory override for dimension floor (never writes to config file).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional path to write JSON evaluation summary (never touches config/).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run tuning evaluation from CLI and print report cleanly."""
    args = build_parser().parse_args(argv)
    report = evaluate_dataset(
        dataset_path=args.dataset,
        config_path=args.config,
        t_go=args.t_go,
        t_no=args.t_no,
        floor=args.floor,
    )
    print(format_report(report))

    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(asdict(report), indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
