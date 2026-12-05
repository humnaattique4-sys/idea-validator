"""Unit tests for versioned rubric YAML files and RubricLoader."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from rubrics import (
    REQUIRED_SCORE_LEVELS,
    RubricLoader,
    get_rubric_version_string,
    load_all_rubrics,
    load_rubric,
)
from shared.schemas import ALL_DIMENSIONS, DimensionName


def test_load_all_shipped_rubrics_and_version_strings() -> None:
    loaded = load_all_rubrics()
    assert set(loaded.keys()) == set(ALL_DIMENSIONS)

    for dim in ALL_DIMENSIONS:
        rubric = loaded[dim]
        assert rubric.dimension == dim
        assert rubric.version == 1
        assert rubric.scale == "0-5"
        assert rubric.version_string == f"{dim.value}@v1"
        assert get_rubric_version_string(dim) == f"{dim.value}@v1"
        assert set(rubric.anchors.keys()) == set(REQUIRED_SCORE_LEVELS)
        assert len(rubric.features) >= 1
        assert {"score", "confidence", "evidence_ids", "reason"}.issubset(
            set(rubric.output_schema)
        )
        covered_levels = {ex.expected.score for ex in rubric.examples}
        assert covered_levels == set(REQUIRED_SCORE_LEVELS)


def test_loader_fails_clearly_when_anchor_is_missing(tmp_path: Path) -> None:
    source = Path(__file__).resolve().parents[1] / "demand_pain.v1.yaml"
    data = yaml.safe_load(source.read_text(encoding="utf-8"))
    del data["anchors"][4]
    bad_file = tmp_path / "demand_pain.v1.yaml"
    bad_file.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")

    with pytest.raises(ValidationError, match=r"missing anchor\(s\).*\[4\]"):
        load_rubric(DimensionName.DEMAND_PAIN, version=1, rubrics_dir=tmp_path)


def test_loader_fails_clearly_when_example_level_is_missing(tmp_path: Path) -> None:
    source = Path(__file__).resolve().parents[1] / "competition.v1.yaml"
    data = yaml.safe_load(source.read_text(encoding="utf-8"))
    data["examples"] = [ex for ex in data["examples"] if ex["expected"]["score"] != 2]
    bad_file = tmp_path / "competition.v1.yaml"
    bad_file.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")

    with pytest.raises(ValidationError, match=r"missing worked example\(s\).*\[2\]"):
        load_rubric(DimensionName.COMPETITION, version=1, rubrics_dir=tmp_path)


def test_loader_resolves_latest_version_and_checks_filename_mismatch(tmp_path: Path) -> None:
    source = Path(__file__).resolve().parents[1] / "risk.v1.yaml"
    data = yaml.safe_load(source.read_text(encoding="utf-8"))

    (tmp_path / "risk.v1.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    data_v2 = dict(data, version=2)
    (tmp_path / "risk.v2.yaml").write_text(
        yaml.safe_dump(data_v2, sort_keys=False), encoding="utf-8"
    )

    latest = load_rubric("risk", rubrics_dir=tmp_path)
    assert latest.version == 2
    assert latest.version_string == "risk@v2"

    # Mismatched filename vs metadata version should fail clearly.
    (tmp_path / "risk.v3.yaml").write_text(
        yaml.safe_dump(data_v2, sort_keys=False), encoding="utf-8"
    )
    loader = RubricLoader(rubrics_dir=tmp_path)
    with pytest.raises(ValueError, match="does not match rubric metadata"):
        loader.load_file(tmp_path / "risk.v3.yaml")


def test_loader_fails_when_rubric_missing(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="No versioned rubric YAML files found"):
        load_rubric(DimensionName.LEARNING, rubrics_dir=tmp_path)
