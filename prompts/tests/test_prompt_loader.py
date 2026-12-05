"""Unit tests for versioned prompts/ YAML files and PromptLoader."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from prompts import PromptLoader, load_all_prompts, load_prompt


def test_load_all_shipped_prompts_and_version_strings() -> None:
    loaded = load_all_prompts()
    assert set(loaded.keys()) == {"ideator", "gap_analyst", "skeptic"}
    assert loaded["ideator"].version_string == "ideator@v1"
    assert loaded["gap_analyst"].version_string == "gap_analyst@v1"
    assert loaded["skeptic"].version_string == "skeptic@v1"


def test_prompt_loader_detects_missing_or_mismatched_metadata(tmp_path: Path) -> None:
    source = Path(__file__).resolve().parents[1] / "ideator.v1.yaml"
    data = yaml.safe_load(source.read_text(encoding="utf-8"))
    bad_data = dict(data, version=2)
    bad_file = tmp_path / "ideator.v1.yaml"
    bad_file.write_text(yaml.safe_dump(bad_data, sort_keys=False), encoding="utf-8")

    loader = PromptLoader(prompts_dir=tmp_path)
    with pytest.raises(ValueError, match="does not match prompt metadata"):
        loader.load_file(bad_file)

    with pytest.raises(FileNotFoundError, match="No versioned prompt YAML files found"):
        load_prompt("skeptic", prompts_dir=tmp_path)
