"""Tests for the offline evaluation harness Kubernetes Job."""

from __future__ import annotations

import json
from pathlib import Path

from eval.labelled.schema import LabelledDataset, LabelledIdeaRow
from jobs.evaluation.run_eval_job import main, run_evaluation_job
from shared.schemas import ALL_DIMENSIONS, DimensionScore, GateInputs, StudentProfile


def _make_row(*, idea_id: str, score_val: float, expected: str) -> LabelledIdeaRow:
    profile = StudentProfile(
        user_id="eval_user",
        skills=["python", "fastapi"],
        hours_per_week=15.0,
        weeks_available=12.0,
        team_size=2,
        compute="laptop",
        goal="startup",
        interests=["devtools"],
    )
    scores = [
        DimensionScore(
            dimension=dim,
            score=score_val,
            confidence=0.85,
            evidence_ids=["card_1#c0"],
            reason="Synthetic test evidence",
            rubric_version=f"{dim}@v1",
            model="test-fixture",
        )
        for dim in ALL_DIMENSIONS
    ]
    return LabelledIdeaRow(
        status="LABELLED",
        idea_id=idea_id,
        title=f"Idea {idea_id}",
        summary="Synthetic evaluation case",
        profile=profile,
        gate_inputs=GateInputs(n_sources=5, n_platforms=2, estimated_hours=60.0),
        scores=scores,
        expected_verdict=expected,  # type: ignore[arg-type]
        labelled_by="test",
        notes="Unit test row",
    )


def test_run_evaluation_job_writes_json_and_markdown(tmp_path: Path) -> None:
    dataset = LabelledDataset(
        dataset_version="1.0",
        description="Synthetic unit test dataset",
        rows=[
            _make_row(idea_id="case_go", score_val=4.5, expected="GO"),
            _make_row(idea_id="case_nogo", score_val=1.5, expected="NO-GO"),
        ],
    )
    dataset_path = tmp_path / "dataset.json"
    dataset_path.write_text(dataset.model_dump_json(indent=2), encoding="utf-8")
    out_dir = tmp_path / "results"

    json_path, md_path, report = run_evaluation_job(
        dataset_path=dataset_path,
        config_path=Path("config/verdict.yaml"),
        output_dir=out_dir,
    )

    assert json_path.exists()
    assert md_path.exists()
    assert report.evaluated_rows == 2
    assert report.matched_rows == 2
    assert report.accuracy == 1.0

    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert payload["confusion_matrix"]["GO"]["GO"] == 1
    assert payload["confusion_matrix"]["NO-GO"]["NO-GO"] == 1

    md_text = md_path.read_text(encoding="utf-8")
    assert "# Evaluation Harness Summary" in md_text
    assert "100.0%" in md_text


def test_evaluation_job_cli_exit_zero(tmp_path: Path) -> None:
    dataset = LabelledDataset(
        dataset_version="1.0",
        description="Synthetic CLI test dataset",
        rows=[_make_row(idea_id="case_go", score_val=4.5, expected="GO")],
    )
    dataset_path = tmp_path / "dataset.json"
    dataset_path.write_text(dataset.model_dump_json(indent=2), encoding="utf-8")
    out_dir = tmp_path / "out"

    rc = main(["--dataset", str(dataset_path), "--output-dir", str(out_dir)])
    assert rc == 0
    assert (out_dir / "evaluation-summary.json").exists()
    assert (out_dir / "evaluation-summary.md").exists()
