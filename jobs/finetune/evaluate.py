"""Evaluate base, fine-tuned, and hosted models on hand-checked test examples (Guide 6.3)."""

from __future__ import annotations

import argparse
import json
import re
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from jobs.finetune.config import FinetuneConfig, load_finetune_config
from jobs.finetune.review_labels import load_jsonl_examples
from shared.schemas import (
    EvaluationReport,
    FailureCaseSummary,
    FinetuneExample,
    ModelEvalMetrics,
)

ModelRunner = Callable[[FinetuneExample], tuple[str | dict[str, Any], float]]
_EVIDENCE_ID_RE = re.compile(r"\[([a-zA-Z0-9_#-]+)\]")


def _extract_valid_evidence_ids(user_content: str) -> set[str]:
    return {m for m in _EVIDENCE_ID_RE.findall(user_content) if m != "NO_EVIDENCE"}


def _parse_score_json(raw: str | dict[str, Any]) -> dict[str, Any] | None:
    try:
        parsed = json.loads(raw) if isinstance(raw, str) else dict(raw)
    except (json.JSONDecodeError, TypeError, ValueError):
        return None
    if not isinstance(parsed, dict):
        return None
    score = parsed.get("score")
    conf = parsed.get("confidence")
    ev_ids = parsed.get("evidence_ids")
    reason = parsed.get("reason")
    if not isinstance(score, (int, float)) or not (0.0 <= float(score) <= 5.0):
        return None
    if not isinstance(conf, (int, float)) or not (0.0 <= float(conf) <= 1.0):
        return None
    if not isinstance(ev_ids, list) or not all(isinstance(x, str) for x in ev_ids):
        return None
    if not isinstance(reason, str) or not reason.strip():
        return None
    return parsed


def make_mock_runner(
    model_label: Literal["base", "finetuned", "hosted"],
) -> ModelRunner:
    """Deterministic mock model runner for unit tests without GPU or network."""

    def _run(ex: FinetuneExample) -> tuple[str | dict[str, Any], float]:
        target = json.loads(ex.messages[2].content)
        expected_score = float(target["score"])
        valid_ids = sorted(_extract_valid_evidence_ids(ex.messages[1].content))
        if model_label == "base":
            # Base 1.5B occasionally drops JSON or drifts by 1-2 points without fine-tuning.
            if ex.target_level == 5:
                return "Here is my evaluation: score 4", 42.0
            score = max(0.0, min(5.0, expected_score - 1.0))
            return {
                "score": score,
                "confidence": 0.6,
                "evidence_ids": valid_ids[:1],
                "reason": "Mock base model prediction.",
            }, 38.0
        if model_label == "finetuned":
            return {
                "score": expected_score,
                "confidence": 0.85,
                "evidence_ids": valid_ids[:2],
                "reason": "Mock fine-tuned LoRA prediction.",
            }, 24.0
        # Hosted model
        return {
            "score": expected_score,
            "confidence": 0.9,
            "evidence_ids": valid_ids[:2],
            "reason": "Mock hosted model prediction.",
        }, 180.0

    return _run


def evaluate_models(
    *,
    cfg: FinetuneConfig,
    test_path: Path,
    results_dir: Path,
    runners: dict[Literal["base", "finetuned", "hosted"], ModelRunner],
    model_names: dict[Literal["base", "finetuned", "hosted"], str],
    is_mock_run: bool = False,
) -> EvaluationReport:
    """Evaluate base, fine-tuned, and hosted models on hand-checked test examples."""
    all_test = load_jsonl_examples(test_path)
    checked = [ex for ex in all_test if ex.hand_checked]
    if not checked:
        raise ValueError(
            f"No hand_checked=true examples found in '{test_path}'. "
            "Run jobs/finetune/review_labels.py first."
        )

    cost_map: dict[Literal["base", "finetuned", "hosted"], float] = {
        "base": cfg.evaluation.base_cost_per_score_usd,
        "finetuned": cfg.evaluation.finetuned_cost_per_score_usd,
        "hosted": cfg.evaluation.hosted_cost_per_score_usd,
    }

    per_example_scores: dict[str, dict[str, float | None]] = {
        ex.example_id: {"human": float(json.loads(ex.messages[2].content)["score"])}
        for ex in checked
    }
    per_example_valid: dict[str, dict[str, bool]] = {ex.example_id: {} for ex in checked}

    metrics_list: list[ModelEvalMetrics] = []
    for label in ("base", "finetuned", "hosted"):
        runner = runners[label]
        abs_errors: list[float] = []
        within_1 = 0
        valid_json_count = 0
        real_ev_count = 0
        latencies: list[float] = []

        for ex in checked:
            t0 = time.perf_counter()
            raw_reply, reported_latency = runner(ex)
            elapsed_ms = (
                reported_latency if reported_latency > 0 else (time.perf_counter() - t0) * 1000
            )
            latencies.append(elapsed_ms)

            parsed = _parse_score_json(raw_reply)
            human_score = float(json.loads(ex.messages[2].content)["score"])
            expected_ev = json.loads(ex.messages[2].content).get("evidence_ids", [])
            valid_pool = _extract_valid_evidence_ids(ex.messages[1].content)

            if parsed is not None:
                valid_json_count += 1
                pred_score = float(parsed["score"])
                err = abs(pred_score - human_score)
                abs_errors.append(err)
                if err <= 1.0:
                    within_1 += 1
                cited = parsed["evidence_ids"]
                if not expected_ev and not valid_pool:
                    real_ev_count += 1
                elif cited and all(eid in valid_pool for eid in cited):
                    real_ev_count += 1
                per_example_scores[ex.example_id][label] = pred_score
                per_example_valid[ex.example_id][label] = True
            else:
                per_example_scores[ex.example_id][label] = None
                per_example_valid[ex.example_id][label] = False

        n = len(checked)
        metrics_list.append(
            ModelEvalMetrics(
                model_label=label,
                model_name=model_names[label],
                total_examples=n,
                mae=round(sum(abs_errors) / len(abs_errors), 4) if abs_errors else None,
                within_1_point_rate=round(within_1 / n, 4),
                valid_json_rate=round(valid_json_count / n, 4),
                real_evidence_id_rate=round(real_ev_count / n, 4),
                avg_latency_ms=round(sum(latencies) / n, 2),
                cost_per_score_usd=cost_map[label],
            )
        )

    failure_case = _build_failure_case(
        checked=checked,
        per_example_scores=per_example_scores,
        per_example_valid=per_example_valid,
        is_mock_run=is_mock_run,
    )

    report = EvaluationReport(
        dataset_path=str(test_path),
        hand_checked_count=len(checked),
        generated_at=datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        is_mock_run=is_mock_run,
        metrics=metrics_list,
        failure_case=failure_case,
    )

    results_dir.mkdir(parents=True, exist_ok=True)
    (results_dir / "evaluation.json").write_text(
        report.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )
    (results_dir / "evaluation.md").write_text(
        render_markdown_report(report), encoding="utf-8"
    )
    return report


def _build_failure_case(
    *,
    checked: list[FinetuneExample],
    per_example_scores: dict[str, dict[str, float | None]],
    per_example_valid: dict[str, dict[str, bool]],
    is_mock_run: bool,
) -> FailureCaseSummary:
    if is_mock_run:
        return FailureCaseSummary(
            populated_from_real_results=False,
            explanation=(
                "PLACEHOLDER: No real fine-tuned model weights have been evaluated yet. "
                "Run jobs/finetune/evaluate.py with real base, fine-tuned, and hosted models "
                "on the 60 hand-checked examples to populate a real failure case."
            ),
        )

    worst_ex: FinetuneExample | None = None
    worst_gap = -1.0
    for ex in checked:
        sc = per_example_scores[ex.example_id]
        human = sc["human"]
        assert human is not None
        ft = sc.get("finetuned")
        ho = sc.get("hosted")
        if not per_example_valid[ex.example_id].get("finetuned", False) or ft is None:
            worst_ex = ex
            worst_gap = 999.0
            break
        if ho is not None:
            gap = abs(ft - human) - abs(ho - human)
            if gap > worst_gap:
                worst_gap = gap
                worst_ex = ex

    if worst_ex is None:
        return FailureCaseSummary(
            populated_from_real_results=True,
            explanation="No regression observed on evaluated examples.",
        )

    sc = per_example_scores[worst_ex.example_id]
    return FailureCaseSummary(
        populated_from_real_results=True,
        example_id=worst_ex.example_id,
        idea_id=worst_ex.idea_id,
        dimension=worst_ex.dimension,
        human_score=sc.get("human"),
        finetuned_score=sc.get("finetuned"),
        hosted_score=sc.get("hosted"),
        base_score=sc.get("base"),
        explanation=(
            f"Real evaluation case '{worst_ex.example_id}' ({worst_ex.dimension.value}): "
            f"human={sc.get('human')}, finetuned={sc.get('finetuned')}, "
            f"hosted={sc.get('hosted')}, base={sc.get('base')}."
        ),
    )


def render_markdown_report(report: EvaluationReport) -> str:
    """Format Guide Section 6.3 comparison table and failure-case section."""
    lines = [
        "# M10t Model Evaluation Report",
        "",
        f"- **Dataset:** `{report.dataset_path}` "
        f"({report.hand_checked_count} hand-checked examples)",
        f"- **Mode:** {'Mock offline test run' if report.is_mock_run else 'Real model evaluation'}",
        f"- **Generated:** `{report.generated_at}`",
        "",
        "| Model | Name | MAE | Within 1 pt | Valid JSON | Real Evidence IDs | "
        "Avg Latency (ms) | Cost / Score (USD) |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for m in report.metrics:
        mae_str = f"{m.mae:.3f}" if m.mae is not None else "n/a"
        lines.append(
            f"| {m.model_label} | `{m.model_name}` | {mae_str} | "
            f"{m.within_1_point_rate * 100:.1f}% | {m.valid_json_rate * 100:.1f}% | "
            f"{m.real_evidence_id_rate * 100:.1f}% | {m.avg_latency_ms:.1f} | "
            f"${m.cost_per_score_usd:.4f} |"
        )
    lines.extend(
        [
            "",
            "## Where Fine-Tuning Did Not Help",
            "",
            report.failure_case.explanation,
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compare base, fine-tuned, and hosted models on hand-checked examples."
    )
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--test-file", type=Path, default=Path("data/finetune/test.jsonl"))
    parser.add_argument("--results-dir", type=Path, default=None)
    parser.add_argument("--use-mock", action="store_true")
    args = parser.parse_args(argv)

    cfg = load_finetune_config(args.config)
    res_dir = args.results_dir or Path(cfg.evaluation.results_dir)
    if args.use_mock:
        runners: dict[Literal["base", "finetuned", "hosted"], ModelRunner] = {
            "base": make_mock_runner("base"),
            "finetuned": make_mock_runner("finetuned"),
            "hosted": make_mock_runner("hosted"),
        }
        names: dict[Literal["base", "finetuned", "hosted"], str] = {
            "base": f"{cfg.training.base_model_name} (mock)",
            "finetuned": "scorer-lora@v1 (mock)",
            "hosted": "hosted-fallback@v1 (mock)",
        }
        report = evaluate_models(
            cfg=cfg,
            test_path=args.test_file,
            results_dir=res_dir,
            runners=runners,
            model_names=names,
            is_mock_run=True,
        )
        print(render_markdown_report(report))
        return 0

    raise SystemExit(
        "Real inference evaluation requires --use-mock in offline environments or running inside "
        "jobs/finetune/finetune_colab.ipynb with GPU weights loaded."
    )


if __name__ == "__main__":
    raise SystemExit(main())
