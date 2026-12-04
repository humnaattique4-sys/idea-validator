"""Export JSON Schema files for all shared models into libs/schemas/json/."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel

from .api import (
    ApproveRequest,
    ApproveResponse,
    CardsListResponse,
    DiscoverRequest,
    DiscoverResponse,
    RunCreateRequest,
    RunEvent,
    RunRecord,
    RunTraceResponse,
    SearchRequest,
    SearchResponse,
    StoredVerdictRecord,
    TraceCreateResponse,
    ValidateRequest,
    ValidateResponse,
)
from .cards import EvidenceItem, IdeaCard, StudentProfile
from .scoring import DimensionScore
from .trace import TraceRecord
from .verdict import Verdict, VerdictRequest, WhatIfRequest

SCHEMA_MODELS: dict[str, type[BaseModel]] = {
    "idea_card": IdeaCard,
    "student_profile": StudentProfile,
    "evidence_item": EvidenceItem,
    "dimension_score": DimensionScore,
    "verdict": Verdict,
    "verdict_request": VerdictRequest,
    "whatif_request": WhatIfRequest,
    "trace_record": TraceRecord,
    "search_request": SearchRequest,
    "search_response": SearchResponse,
    "cards_list_response": CardsListResponse,
    "trace_create_response": TraceCreateResponse,
    "run_trace_response": RunTraceResponse,
    "run_create_request": RunCreateRequest,
    "run_record": RunRecord,
    "stored_verdict_record": StoredVerdictRecord,
    "discover_request": DiscoverRequest,
    "discover_response": DiscoverResponse,
    "validate_request": ValidateRequest,
    "validate_response": ValidateResponse,
    "run_event": RunEvent,
    "approve_request": ApproveRequest,
    "approve_response": ApproveResponse,
}


def export_all(output_dir: Path | None = None) -> list[Path]:
    """Write formatted JSON Schema files to libs/schemas/json/."""
    target = output_dir or (Path(__file__).resolve().parent / "json")
    target.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for name, model in SCHEMA_MODELS.items():
        path = target / f"{name}.schema.json"
        schema = model.model_json_schema()
        path.write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        written.append(path)
    return written


if __name__ == "__main__":
    files = export_all()
    print(f"Exported {len(files)} JSON schemas to {files[0].parent}")
