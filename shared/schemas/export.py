"""Export canonical JSON Schema files into schemas/json/ (Guide Section 2)."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel

from shared.schemas.cards import EvidenceItem, IdeaCard, StudentProfile
from shared.schemas.scoring import DimensionScore
from shared.schemas.trace import TraceRecord
from shared.schemas.validators import (
    AbstainResult,
    ValidateScoresRequest,
    ValidateScoresResponse,
)
from shared.schemas.verdict import (
    ChallengeObjection,
    GateInputs,
    Verdict,
    VerdictRequest,
    WhatIfRequest,
)

EXPORT_MODELS: dict[str, type[BaseModel]] = {
    "idea_card": IdeaCard,
    "student_profile": StudentProfile,
    "evidence_item": EvidenceItem,
    "dimension_score": DimensionScore,
    "gate_inputs": GateInputs,
    "challenge_objection": ChallengeObjection,
    "verdict_request": VerdictRequest,
    "whatif_request": WhatIfRequest,
    "verdict": Verdict,
    "trace_record": TraceRecord,
    "abstain_result": AbstainResult,
    "validate_scores_request": ValidateScoresRequest,
    "validate_scores_response": ValidateScoresResponse,
}


def export_json_schemas(output_dir: Path) -> list[Path]:
    """Write formatted JSON Schema files for all shared contracts."""
    output_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for name, model_cls in EXPORT_MODELS.items():
        target = output_dir / f"{name}.schema.json"
        schema = model_cls.model_json_schema()
        target.write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")
        written.append(target)
    return written


if __name__ == "__main__":
    repo_root = Path(__file__).resolve().parents[2]
    export_json_schemas(repo_root / "schemas" / "json")
