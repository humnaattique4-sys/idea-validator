"""Validated loader for versioned dimension rubrics (Guide Section 10)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from shared.schemas import ALL_DIMENSIONS, DimensionName

REQUIRED_SCORE_LEVELS: tuple[int, ...] = (0, 1, 2, 3, 4, 5)
EXPECTED_OUTPUT_FIELDS: tuple[str, ...] = ("score", "confidence", "evidence_ids", "reason")
_RUBRIC_FILENAME_RE = re.compile(r"^(?P<dimension>[a-z_]+)\.v(?P<version>[1-9]\d*)\.yaml$")


class RubricExpectedOutput(BaseModel):
    """Expected JSON output fields for a worked rubric example."""

    model_config = ConfigDict(extra="forbid")

    score: int = Field(ge=0, le=5)
    confidence: float = Field(ge=0.0, le=1.0)
    evidence_ids: list[str]
    reason: str = Field(min_length=1)


class RubricExample(BaseModel):
    """Single worked example inside a dimension rubric."""

    model_config = ConfigDict(extra="forbid")

    input: str = Field(min_length=1)
    expected: RubricExpectedOutput


class RubricSpec(BaseModel):
    """Schema for a versioned dimension rubric file (Guide Section 10)."""

    model_config = ConfigDict(extra="forbid")

    dimension: DimensionName
    version: int = Field(ge=1)
    scale: str
    anchors: dict[int, str]
    features: list[str] = Field(min_length=1)
    output_schema: list[str]
    examples: list[RubricExample] = Field(min_length=1)

    @field_validator("scale")
    @classmethod
    def validate_scale(cls, value: str) -> str:
        if value.strip() != "0-5":
            raise ValueError(f"Rubric scale must be '0-5', got '{value}'")
        return "0-5"

    @field_validator("anchors", mode="before")
    @classmethod
    def parse_anchor_keys(cls, value: Any) -> dict[int, str]:
        if not isinstance(value, dict):
            raise ValueError("anchors must be a mapping from score level 0-5 to description")
        parsed: dict[int, str] = {}
        for raw_key, raw_desc in value.items():
            try:
                level = int(raw_key)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Anchor key '{raw_key}' is not an integer score 0-5") from exc
            if level not in REQUIRED_SCORE_LEVELS:
                raise ValueError(f"Anchor key {level} is outside allowed range 0-5")
            if not isinstance(raw_desc, str) or not raw_desc.strip():
                raise ValueError(f"Anchor {level} must have a non-empty description")
            parsed[level] = raw_desc.strip()
        return parsed

    @field_validator("output_schema", mode="before")
    @classmethod
    def parse_output_schema(cls, value: Any) -> list[str]:
        if isinstance(value, str):
            fields = [part.strip() for part in value.split(",") if part.strip()]
        elif isinstance(value, list):
            fields = [str(part).strip() for part in value if str(part).strip()]
        else:
            raise ValueError(
                "output_schema must be a comma-separated string or list of field names"
            )
        missing = [field for field in EXPECTED_OUTPUT_FIELDS if field not in fields]
        if missing:
            raise ValueError(f"output_schema missing required field(s): {', '.join(missing)}")
        return fields

    @model_validator(mode="after")
    def validate_completeness(self) -> RubricSpec:
        missing_anchors = [lvl for lvl in REQUIRED_SCORE_LEVELS if lvl not in self.anchors]
        if missing_anchors:
            raise ValueError(
                f"Rubric '{self.dimension.value}@v{self.version}' is missing anchor(s) "
                f"for score level(s): {missing_anchors}"
            )

        covered_levels = {ex.expected.score for ex in self.examples}
        missing_examples = [lvl for lvl in REQUIRED_SCORE_LEVELS if lvl not in covered_levels]
        if missing_examples:
            raise ValueError(
                f"Rubric '{self.dimension.value}@v{self.version}' is missing worked "
                f"example(s) for score level(s): {missing_examples}"
            )
        return self

    @property
    def version_string(self) -> str:
        """Canonical version identifier stamped on DimensionScore records."""
        return f"{self.dimension.value}@v{self.version}"


class RubricLoader:
    """Discovers, validates, and loads versioned YAML rubrics from disk."""

    def __init__(self, rubrics_dir: Path | None = None) -> None:
        self._rubrics_dir = rubrics_dir or Path(__file__).resolve().parent

    @property
    def rubrics_dir(self) -> Path:
        return self._rubrics_dir

    def load_file(self, path: Path) -> RubricSpec:
        """Load and strictly validate a single rubric YAML file."""
        if not path.exists():
            raise FileNotFoundError(f"Rubric file not found: {path}")
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError(f"Rubric file must contain a YAML mapping: {path}")
        spec = RubricSpec.model_validate(raw)

        match = _RUBRIC_FILENAME_RE.match(path.name)
        if match:
            file_dim = match.group("dimension")
            file_ver = int(match.group("version"))
            if file_dim != spec.dimension.value or file_ver != spec.version:
                raise ValueError(
                    f"Filename '{path.name}' does not match rubric metadata "
                    f"'{spec.version_string}'"
                )
        return spec

    def load(self, dimension: DimensionName | str, version: int | None = None) -> RubricSpec:
        """Load a rubric by dimension and optional version (defaults to latest version)."""
        dim = DimensionName(dimension)
        if version is not None:
            candidate = self._rubrics_dir / f"{dim.value}.v{version}.yaml"
            return self.load_file(candidate)

        matching: list[tuple[int, Path]] = []
        for path in self._rubrics_dir.glob(f"{dim.value}.v*.yaml"):
            match = _RUBRIC_FILENAME_RE.match(path.name)
            if match and match.group("dimension") == dim.value:
                matching.append((int(match.group("version")), path))

        if not matching:
            raise FileNotFoundError(
                f"No versioned rubric YAML files found for '{dim.value}' in {self._rubrics_dir}"
            )
        matching.sort(key=lambda item: item[0])
        return self.load_file(matching[-1][1])

    def load_all(self, version: int | None = None) -> dict[DimensionName, RubricSpec]:
        """Load and validate rubrics for all six canonical dimensions."""
        return {dim: self.load(dim, version=version) for dim in ALL_DIMENSIONS}

    def get_version_string(
        self, dimension: DimensionName | str, version: int | None = None
    ) -> str:
        """Return canonical rubric version string such as 'demand_pain@v1'."""
        return self.load(dimension, version=version).version_string


def load_rubric(
    dimension: DimensionName | str,
    version: int | None = None,
    rubrics_dir: Path | None = None,
) -> RubricSpec:
    """Convenience wrapper to load one dimension rubric."""
    return RubricLoader(rubrics_dir=rubrics_dir).load(dimension, version=version)


def load_all_rubrics(
    version: int | None = None,
    rubrics_dir: Path | None = None,
) -> dict[DimensionName, RubricSpec]:
    """Convenience wrapper to load all six dimension rubrics."""
    return RubricLoader(rubrics_dir=rubrics_dir).load_all(version=version)


def get_rubric_version_string(
    dimension: DimensionName | str,
    version: int | None = None,
    rubrics_dir: Path | None = None,
) -> str:
    """Convenience wrapper returning '<dimension>@v<version>'."""
    return RubricLoader(rubrics_dir=rubrics_dir).get_version_string(dimension, version=version)
