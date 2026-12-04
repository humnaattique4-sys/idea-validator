"""Unit tests for eval/tune.py and eval/labelled schemas."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from eval.labelled import LabelledDataset
from eval.tune import DEFAULT_CONFIG_PATH, evaluate_dataset, format_report, main
from services.verdict.src.repositories import ConfigRepository
from services.verdict.src.services import VerdictEngine
from shared.schemas import ALL_DIMENSIONS, DimensionName


def _make_row(
    *,
    status: str,
    idea_id: str,
    scores_map: dict[DimensionName, float],
    expected_verdict: str | None,
    labelled_by: str = "member_1",
    n_sources: int = 4,
    n_platforms: int = 2,
    estimated_hours: float = 100.0,
) -> dict[str, object]:
    return {
        "status": status,
        "idea_id": idea_id,
        "title": f"Fixture {idea_id}",
        "summary": "Synthetic test fixture idea.",
        "profile": {
            "user_id": "test_user",
            "skills": ["python"],
            "hours_per_week": 10,
            "weeks_available": 12,
            "team_size": 2,
            "compute": "laptop",
            "goal": "portfolio",
            "interests": ["devtools"],
        },
        "gate_inputs": {
            "n_sources": n_sources,
            "n_platforms": n_platforms,
            "estimated_hours": estimated_hours,
            "risk_blocker": None,
            "duplicate_product": None,
        },
        "scores": [
            {
                "dimension": dim.value,
                "score": scores_map[dim],
                "confidence": 0.85,
                "evidence_ids": [f"card_{idea_id}_{dim.value}#c0"],
                "features": {},
                "reason": f"Fixture evidence for {dim.value}",
                "rubric_version": f"{dim.value}@v1",
                "model": "fixture-label",
            }
            for dim in ALL_DIMENSIONS
        ],
        "challenges": [],
        "expected_verdict": expected_verdict,
        "labelled_by": labelled_by,
        "notes": "Synthetic fixture row for pytest only.",
    }


def _uniform_scores(val: float) -> dict[DimensionName, float]:
    return {dim: val for dim in ALL_DIMENSIONS}


def test_shipped_template_and_labelled_set_parity_and_placeholder_exit(
    capsys: pytest.CaptureFixture[str],
) -> None:
    eval_dir = Path(__file__).resolve().parents[1] / "labelled"
    template = LabelledDataset.model_validate_json(
        (eval_dir / "labelled_set.template.json").read_text(encoding="utf-8")
    )
    dataset = LabelledDataset.model_validate_json(
        (eval_dir / "labelled_set.json").read_text(encoding="utf-8")
    )

    assert len(template.rows) == 1
    assert len(dataset.rows) == 24
    assert all(row.status == "DRAFT_FOR_REVIEW" for row in dataset.rows)
    assert all(row.labelled_by == "UNREVIEWED" for row in dataset.rows)
    assert all(row.expected_verdict is None for row in dataset.rows)
    assert all(row.is_draft() for row in dataset.rows)

    # Every draft row must execute cleanly through M11 VerdictEngine.
    cfg = ConfigRepository(config_path=DEFAULT_CONFIG_PATH).load()
    engine = VerdictEngine()
    verdicts = [engine.evaluate(row.to_verdict_request(), cfg).verdict for row in dataset.rows]
    assert len(verdicts) == 24

    exit_code = main([])
    assert exit_code == 0
    out = capsys.readouterr().out
    assert "Skipped 24 DRAFT_FOR_REVIEW row(s)" in out
    assert "No real human-labelled rows found" in out


def test_tune_skips_draft_for_review_and_reports_them(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fixture = {
        "dataset_version": "1.0",
        "description": "Mixed status skip test.",
        "rows": [
            _make_row(
                status="DRAFT_FOR_REVIEW",
                idea_id="draft_unreviewed_1",
                scores_map=_uniform_scores(4.0),
                expected_verdict=None,
                labelled_by="UNREVIEWED",
            ),
            _make_row(
                status="LABELLED",
                idea_id="labelled_go_1",
                scores_map=_uniform_scores(4.0),
                expected_verdict="GO",
            ),
        ],
    }
    dataset_path = tmp_path / "draft_mix.json"
    dataset_path.write_text(json.dumps(fixture), encoding="utf-8")

    report = evaluate_dataset(dataset_path=dataset_path)
    assert report.skipped_placeholder_ids == []
    assert report.skipped_draft_ids == ["draft_unreviewed_1"]
    assert report.evaluated_rows == 1
    assert report.matched_rows == 1

    exit_code = main(["--dataset", str(dataset_path)])
    assert exit_code == 0
    out = capsys.readouterr().out
    assert "Skipped 1 DRAFT_FOR_REVIEW row(s): [draft_unreviewed_1]" in out

    # LABELLED row with expected_verdict=None must fail schema validation.
    invalid = {
        "dataset_version": "1.0",
        "description": "Invalid labelled row missing verdict.",
        "rows": [
            _make_row(
                status="LABELLED",
                idea_id="bad_labelled",
                scores_map=_uniform_scores(4.0),
                expected_verdict=None,
            )
        ],
    }
    with pytest.raises(ValidationError, match="expected_verdict"):
        LabelledDataset.model_validate(invalid)


def test_tune_skips_placeholders_builds_matrix_and_reports_false_go_on_nogo(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fixture = {
        "dataset_version": "1.0",
        "description": "Tiny synthetic fixture set for unit tests.",
        "rows": [
            # Placeholder must be skipped even if expected_verdict disagrees.
            _make_row(
                status="PLACEHOLDER",
                idea_id="PLACEHOLDER_skip",
                scores_map=_uniform_scores(4.5),
                expected_verdict="NO-GO",
                labelled_by="PLACEHOLDER",
            ),
            # Human GO, Engine GO (all 4.0 -> score 80.0)
            _make_row(
                status="LABELLED",
                idea_id="fx_go_match",
                scores_map=_uniform_scores(4.0),
                expected_verdict="GO",
            ),
            # Human NO-GO, Engine GO (score 75.0 -> false GO on human NO-GO!)
            _make_row(
                status="LABELLED",
                idea_id="fx_false_go",
                scores_map=_uniform_scores(3.75),
                expected_verdict="NO-GO",
            ),
            # Human INSUFFICIENT_EVIDENCE, Engine INSUFFICIENT_EVIDENCE (n_sources=1)
            _make_row(
                status="LABELLED",
                idea_id="fx_thin",
                scores_map=_uniform_scores(4.0),
                expected_verdict="INSUFFICIENT_EVIDENCE",
                n_sources=1,
                n_platforms=1,
            ),
        ],
    }
    dataset_path = tmp_path / "fixture.json"
    dataset_path.write_text(json.dumps(fixture), encoding="utf-8")

    report = evaluate_dataset(dataset_path=dataset_path)
    assert report.total_rows == 4
    assert report.skipped_placeholder_ids == ["PLACEHOLDER_skip"]
    assert report.evaluated_rows == 3
    assert report.matched_rows == 2
    assert report.confusion_matrix["GO"]["GO"] == 1
    assert report.confusion_matrix["NO-GO"]["GO"] == 1
    assert report.confusion_matrix["INSUFFICIENT_EVIDENCE"]["INSUFFICIENT_EVIDENCE"] == 1
    assert report.engine_go_when_human_nogo_count == 1
    assert report.engine_go_when_human_nogo_ids == ["fx_false_go"]

    exit_code = main(["--dataset", str(dataset_path)])
    assert exit_code == 0
    out = capsys.readouterr().out
    assert "Skipped 1 PLACEHOLDER row(s): [PLACEHOLDER_skip]" in out
    assert "Engine said GO when Human said NO-GO: 1" in out
    assert "fx_false_go" in out


def test_tune_in_memory_overrides_never_modify_verdict_yaml(tmp_path: Path) -> None:
    config_copy = tmp_path / "verdict.yaml"
    original_bytes = DEFAULT_CONFIG_PATH.read_bytes()
    config_copy.write_bytes(original_bytes)

    fixture = {
        "dataset_version": "1.0",
        "description": "Threshold override test fixture.",
        "rows": [
            _make_row(
                status="LABELLED",
                idea_id="fx_threshold",
                scores_map=_uniform_scores(3.6),  # weighted score = 72.0
                expected_verdict="PIVOT",
            ),
        ],
    }
    dataset_path = tmp_path / "fixture_override.json"
    dataset_path.write_text(json.dumps(fixture), encoding="utf-8")

    # Default T_go=70.0 -> score 72.0 predicts GO
    default_report = evaluate_dataset(dataset_path=dataset_path, config_path=config_copy)
    assert default_report.details[0].predicted == "GO"

    # In-memory T_go=75.0 -> score 72.0 predicts PIVOT, while config_copy stays untouched on disk.
    exit_code = main(
        [
            "--dataset",
            str(dataset_path),
            "--config",
            str(config_copy),
            "--t-go",
            "75.0",
            "--t-no",
            "55.0",
            "--floor",
            "2.0",
        ]
    )
    assert exit_code == 0
    assert config_copy.read_bytes() == original_bytes
    assert DEFAULT_CONFIG_PATH.read_bytes() == original_bytes
    tuned_report = evaluate_dataset(
        dataset_path=dataset_path, config_path=config_copy, t_go=75.0, t_no=55.0, floor=2.0
    )
    assert tuned_report.details[0].predicted == "PIVOT"
    assert "T_go=75.0" in format_report(tuned_report)
