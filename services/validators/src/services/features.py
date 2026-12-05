"""Deterministic feature extraction in code matching rubrics/*.v1.yaml."""

from __future__ import annotations

import re
from typing import Any

from shared.schemas import EvidenceItem, IdeaCard, StudentProfile

_COMPLAINT_TERMS = (
    "slow",
    "broken",
    "manual",
    "pain",
    "fail",
    "brittle",
    "hate",
    "missing",
    "workaround",
    "struggle",
    "frustrat",
    "expensive",
    "takes",
    "bug",
    "hard",
)
_FUNDING_RE = re.compile(r"\b(?:series\s+[a-d]|seed|raised|vc|funding|\$\d+[mk])\b", re.IGNORECASE)
_COMPETITOR_TERMS = (
    "competitor",
    "alternative",
    "incumbent",
    "tool",
    "platform",
    "product",
    "rival",
    "existing",
    "app",
)
_INCUMBENT_STRONG_TERMS = ("entrenched", "dominant", "leader", "established", "vc-backed")
_GAP_TERMS = (
    "lack",
    "missing",
    "no tool",
    "doesn't",
    "cannot",
    "manual",
    "workaround",
    "gap",
    "absent",
    "broken",
)
_HOURS_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:hours?|hrs?|h)\b", re.IGNORECASE)
_WEEKS_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:weeks?|wks?)\b", re.IGNORECASE)
_KNOWN_STACK_TOKENS = (
    "python",
    "fastapi",
    "react",
    "typescript",
    "javascript",
    "docker",
    "kubernetes",
    "postgres",
    "redis",
    "pytorch",
    "rust",
    "go",
    "java",
    "ml",
)
_LEGAL_TERMS = (
    "hipaa",
    "ferpa",
    "gdpr",
    "copyright",
    "cease-and-desist",
    "tos violation",
    "prohibit",
    "illegal",
    "piracy",
    "unauthorized",
)
_SAFETY_TERMS = (
    "doxxing",
    "harassment",
    "self-harm",
    "medical diagnosis",
    "unsafe",
    "fraud",
    "exploit",
)
_PII_TERMS = (
    "patient",
    "medical",
    "ssn",
    "biometric",
    "pii",
    "credit card",
    "private message",
    "student record",
)
_PLATFORM_DEP_TERMS = (
    "unofficial api",
    "scraper",
    "single api",
    "vendor lock-in",
    "instagram",
    "tiktok",
    "twitter api",
)


def _tokenize(text: str) -> set[str]:
    return {tok for tok in re.findall(r"[a-z0-9]{3,}", text.lower())}


def compute_demand_pain_features(
    evidence: list[EvidenceItem],
    *,
    trend_growth_override: float | None = None,
    trend_context_provided: bool = False,
) -> dict[str, Any]:
    """Compute features matching rubrics/demand_pain.v1.yaml."""
    n_sources = len({item.card_id for item in evidence})
    n_platforms = len({item.source for item in evidence})

    complaint_count = 0
    for item in evidence:
        q_lower = item.quote.lower()
        matches = sum(1 for term in _COMPLAINT_TERMS if term in q_lower)
        if matches > 0:
            complaint_count += matches

    trend_growth: float | None
    if trend_context_provided or trend_growth_override is not None:
        # M7 trend context explicitly overrides timestamp heuristics; None means unknown.
        trend_growth = trend_growth_override
    else:
        timestamps = sorted(item.retrieved_at for item in evidence if item.retrieved_at)
        if len(timestamps) >= 2:
            midpoint = len(timestamps) // 2
            older = timestamps[:midpoint]
            recent = timestamps[midpoint:]
            trend_growth = round((len(recent) - len(older)) / max(1, len(older)), 3)
            # Positive spread across unique dates indicates accelerating recency.
            if trend_growth == 0.0 and timestamps[-1] > timestamps[0]:
                trend_growth = 0.15
        else:
            trend_growth = None

    return {
        "n_sources": n_sources,
        "n_platforms": n_platforms,
        "complaint_count": complaint_count,
        "trend_growth": trend_growth,
    }


def compute_competition_features(evidence: list[EvidenceItem]) -> dict[str, Any]:
    """Compute features matching rubrics/competition.v1.yaml."""
    competitor_cards: set[str] = set()
    funded_cards: set[str] = set()
    strong_mentions = 0

    for item in evidence:
        q_lower = item.quote.lower()
        if any(term in q_lower for term in _COMPETITOR_TERMS):
            competitor_cards.add(item.card_id)
        if _FUNDING_RE.search(item.quote):
            funded_cards.add(item.card_id)
            competitor_cards.add(item.card_id)
        if any(term in q_lower for term in _INCUMBENT_STRONG_TERMS):
            strong_mentions += 1

    competitor_count = len(competitor_cards)
    funded_count = len(funded_cards)
    market_saturation = round(min(1.0, competitor_count / 15.0), 3)
    incumbent_strength = round(
        min(1.0, (funded_count * 0.2) + (strong_mentions * 0.15)),
        3,
    )
    return {
        "competitor_count": competitor_count,
        "funded_competitor_count": funded_count,
        "market_saturation": market_saturation,
        "incumbent_strength": incumbent_strength,
    }


def compute_differentiation_features(
    idea: IdeaCard, evidence: list[EvidenceItem]
) -> dict[str, Any]:
    """Compute features matching rubrics/differentiation.v1.yaml."""
    gap_cards: set[str] = set()
    feature_gap_count = 0
    for item in evidence:
        q_lower = item.quote.lower()
        if any(term in q_lower for term in _GAP_TERMS):
            feature_gap_count += 1
            gap_cards.add(item.card_id)

    idea_tokens = _tokenize(f"{idea.summary} {idea.problem} {idea.text}")
    evidence_tokens = _tokenize(" ".join(item.quote for item in evidence))
    union = idea_tokens | evidence_tokens
    overlap_ratio = round(len(idea_tokens & evidence_tokens) / len(union), 3) if union else 0.0
    workflow_delta = round(
        max(0.0, min(1.0, (1.0 - overlap_ratio) * (1.0 if feature_gap_count > 0 else 0.5))),
        3,
    )

    return {
        "feature_gap_count": feature_gap_count,
        "overlap_ratio": overlap_ratio,
        "unique_pain_count": len(gap_cards),
        "workflow_delta": workflow_delta,
    }


def compute_feasibility_features(
    idea: IdeaCard,
    profile: StudentProfile,
    evidence: list[EvidenceItem],
    *,
    hours_per_week_is_per_person: bool = True,
    default_estimated_hours: float = 120.0,
) -> dict[str, Any]:
    """Compute features matching rubrics/feasibility.v1.yaml."""
    multiplier = profile.team_size if hours_per_week_is_per_person else 1
    available_hours = round(profile.hours_per_week * profile.weeks_available * multiplier, 2)

    combined_text = f"{idea.summary} {idea.problem} {idea.text} " + " ".join(
        item.quote for item in evidence
    )
    hours_matches = [float(m) for m in _HOURS_RE.findall(combined_text)]
    if hours_matches:
        estimated_hours = round(sum(hours_matches) / len(hours_matches), 2)
    else:
        weeks_matches = [float(m) for m in _WEEKS_RE.findall(combined_text)]
        if weeks_matches:
            estimated_hours = round((sum(weeks_matches) / len(weeks_matches)) * 20.0, 2)
        else:
            estimated_hours = default_estimated_hours

    lower_combined = combined_text.lower()
    detected_stack = [tok for tok in _KNOWN_STACK_TOKENS if tok in lower_combined]
    student_skills = {s.strip().lower() for s in profile.skills}
    if detected_stack:
        matched = sum(1 for tok in detected_stack if tok in student_skills)
        skill_match_ratio = round(matched / len(detected_stack), 3)
    else:
        skill_match_ratio = 1.0 if student_skills else 0.5

    if any(term in lower_combined for term in ("a100", "gpu cluster", "multi-gpu")):
        compute_fit = {"laptop": 0.0, "free_gpu": 0.5, "paid": 1.0}[profile.compute]
    elif any(term in lower_combined for term in ("gpu", "cuda", "fine-tune", "lora")):
        compute_fit = {"laptop": 0.4, "free_gpu": 1.0, "paid": 1.0}[profile.compute]
    else:
        compute_fit = 1.0

    return {
        "estimated_hours": estimated_hours,
        "available_hours": available_hours,
        "skill_match_ratio": skill_match_ratio,
        "compute_fit": compute_fit,
    }


def compute_risk_features(idea: IdeaCard, evidence: list[EvidenceItem]) -> dict[str, Any]:
    """Compute features matching rubrics/risk.v1.yaml."""
    combined = f"{idea.summary} {idea.problem} {idea.text} " + " ".join(
        item.quote for item in evidence
    )
    lower = combined.lower()

    legal_flag_count = sum(1 for term in _LEGAL_TERMS if term in lower)
    safety_concern_count = sum(1 for term in _SAFETY_TERMS if term in lower)
    pii_hits = sum(1 for term in _PII_TERMS if term in lower)
    dep_hits = sum(1 for term in _PLATFORM_DEP_TERMS if term in lower)

    privacy_exposure = round(min(1.0, pii_hits * 0.25), 3)
    platform_dependency_score = round(min(1.0, dep_hits * 0.30), 3)

    return {
        "legal_flag_count": legal_flag_count,
        "privacy_exposure": privacy_exposure,
        "platform_dependency_score": platform_dependency_score,
        "safety_concern_count": safety_concern_count,
    }


def compute_learning_features(
    idea: IdeaCard,
    profile: StudentProfile,
    evidence: list[EvidenceItem],
    *,
    feasibility_features: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute features matching rubrics/learning.v1.yaml."""
    combined = f"{idea.summary} {idea.problem} {idea.text} " + " ".join(
        item.quote for item in evidence
    )
    lower = combined.lower()

    student_skills = {s.strip().lower() for s in profile.skills if s.strip()}
    if student_skills:
        skill_hits = sum(1 for skill in student_skills if skill in lower)
        target_skill_overlap = round(min(1.0, skill_hits / len(student_skills)), 3)
    else:
        target_skill_overlap = 0.0

    interests = {i.strip().lower() for i in profile.interests if i.strip()}
    niche_tags = {t.strip().lower() for t in idea.niche_tags}
    if interests:
        interest_hits = sum(
            1 for interest in interests if interest in lower or interest in niche_tags
        )
        domain_interest_match = round(min(1.0, interest_hits / len(interests)), 3)
    else:
        domain_interest_match = 0.5

    novelty_signals = sum(
        1
        for kw in ("rag", "agent", "kubernetes", "pipeline", "eval", "fastapi", "ml")
        if kw in lower
    )
    portfolio_novelty = round(min(1.0, 0.3 + novelty_signals * 0.15), 3)

    if feasibility_features:
        est = float(feasibility_features.get("estimated_hours", 120.0))
        avail = max(1.0, float(feasibility_features.get("available_hours", 240.0)))
        ratio = est / avail
        complexity_fit = round(max(0.1, min(1.0, 1.0 - max(0.0, ratio - 0.65))), 3)
    else:
        complexity_fit = 0.75

    return {
        "target_skill_overlap": target_skill_overlap,
        "portfolio_novelty": portfolio_novelty,
        "complexity_fit": complexity_fit,
        "domain_interest_match": domain_interest_match,
    }
