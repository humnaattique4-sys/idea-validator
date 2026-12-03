"""Canonical shared Pydantic schemas for Idea Validator (Guide Section 2)."""

from shared.schemas.cards import EvidenceItem, IdeaCard, StudentProfile
from shared.schemas.scoring import (
    ALL_DIMENSIONS,
    FIRST_FIVE_DIMENSIONS,
    DimensionName,
    DimensionScore,
)
from shared.schemas.trace import TraceRecord
from shared.schemas.validators import (
    AbstainResult,
    ValidateScoresRequest,
    ValidateScoresResponse,
)
from shared.schemas.verdict import (
    ChallengeObjection,
    GateDecision,
    GateInputs,
    GateResults,
    SensitivitySummary,
    StabilityLabel,
    ThresholdSnapshot,
    Verdict,
    VerdictConfigOverride,
    VerdictLabel,
    VerdictRequest,
    VerdictVersions,
    WhatIfRequest,
    WhatIfSuggestion,
)

__all__ = [
    "ALL_DIMENSIONS",
    "AbstainResult",
    "ChallengeObjection",
    "DimensionName",
    "DimensionScore",
    "EvidenceItem",
    "FIRST_FIVE_DIMENSIONS",
    "GateDecision",
    "GateInputs",
    "GateResults",
    "IdeaCard",
    "SensitivitySummary",
    "StabilityLabel",
    "StudentProfile",
    "ThresholdSnapshot",
    "TraceRecord",
    "ValidateScoresRequest",
    "ValidateScoresResponse",
    "Verdict",
    "VerdictConfigOverride",
    "VerdictLabel",
    "VerdictRequest",
    "VerdictVersions",
    "WhatIfRequest",
    "WhatIfSuggestion",
]
