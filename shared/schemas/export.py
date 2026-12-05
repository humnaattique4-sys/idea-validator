"""Export canonical JSON Schema files into schemas/json/ (Guide Section 2)."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel

from shared.schemas.analyst import (
    AnalyzeRequest,
    AnalyzeResponse,
    GapsListResponse,
    NicheGap,
    NichesListResponse,
    NicheStat,
    NicheSummary,
    TrendGrowthRequest,
    TrendGrowthResponse,
)
from shared.schemas.cards import EvidenceItem, IdeaCard, StudentProfile
from shared.schemas.critic import (
    ApprovalCheckRequest,
    ApprovalCheckResponse,
    BudgetConfig,
    ChallengeCheckRequest,
    ChallengeCheckResponse,
    ClaimCheckRequest,
    ClaimCheckResponse,
    InputRailRequest,
    InputRailResponse,
    U8ChallengeRequest,
    U8ChallengeResponse,
)
from shared.schemas.ideation import (
    GapAnalystOutput,
    GenerateRequest,
    GenerateResponse,
    IdeatorOutput,
    ProposedIdea,
    SkepticOutput,
)
from shared.schemas.orchestrator import (
    AnswerRequest,
    ApprovalDecisionRequest,
    ChallengeRunRequest,
    DiscoverRequest,
    DiscoverStubResponse,
    ProgressEvent,
    RunSnapshot,
    ValidateRequest,
    WhatIfRunRequest,
)
from shared.schemas.scorer import (
    EvaluationReport,
    FinetuneExample,
    LoraTrainingSettings,
    ScoreRequest,
)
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
    "budget_config": BudgetConfig,
    "claim_check_request": ClaimCheckRequest,
    "claim_check_response": ClaimCheckResponse,
    "challenge_check_request": ChallengeCheckRequest,
    "challenge_check_response": ChallengeCheckResponse,
    "u8_challenge_request": U8ChallengeRequest,
    "u8_challenge_response": U8ChallengeResponse,
    "input_rail_request": InputRailRequest,
    "input_rail_response": InputRailResponse,
    "approval_check_request": ApprovalCheckRequest,
    "approval_check_response": ApprovalCheckResponse,
    "niche_summary": NicheSummary,
    "niche_stat": NicheStat,
    "niche_gap": NicheGap,
    "analyze_request": AnalyzeRequest,
    "analyze_response": AnalyzeResponse,
    "niches_list_response": NichesListResponse,
    "gaps_list_response": GapsListResponse,
    "trend_growth_request": TrendGrowthRequest,
    "trend_growth_response": TrendGrowthResponse,
    "validate_request": ValidateRequest,
    "answer_request": AnswerRequest,
    "approval_decision_request": ApprovalDecisionRequest,
    "challenge_run_request": ChallengeRunRequest,
    "whatif_run_request": WhatIfRunRequest,
    "run_snapshot": RunSnapshot,
    "progress_event": ProgressEvent,
    "discover_request": DiscoverRequest,
    "discover_stub_response": DiscoverStubResponse,
    "ideator_output": IdeatorOutput,
    "gap_analyst_output": GapAnalystOutput,
    "skeptic_output": SkepticOutput,
    "proposed_idea": ProposedIdea,
    "generate_request": GenerateRequest,
    "generate_response": GenerateResponse,
    "score_request": ScoreRequest,
    "finetune_example": FinetuneExample,
    "lora_training_settings": LoraTrainingSettings,
    "evaluation_report": EvaluationReport,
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
