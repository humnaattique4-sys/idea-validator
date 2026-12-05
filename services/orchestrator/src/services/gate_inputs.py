"""Deterministic M11 gate-input derivation and step input hashing for M3 Orchestrator."""

from __future__ import annotations

import hashlib
import json
import re
from difflib import SequenceMatcher
from typing import Any

from services.orchestrator.src.repositories.config_repository import WorkflowPolicyConfig
from shared.schemas import (
    DimensionName,
    DimensionScore,
    EvidenceItem,
    IdeaCard,
    StudentProfile,
)


def compute_step_hash(payload: Any) -> str:
    """Return a deterministic short SHA-256 digest for selective U7 step re-runs."""
    serialized = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()[:16]


def build_input_hashes(
    *,
    idea: IdeaCard,
    m6_query: str | None,
    profile: StudentProfile,
    estimated_hours: float | None,
    evidence: list[EvidenceItem],
    trend_growth: float | None,
    trend_matched: bool | None,
) -> dict[str, str]:
    """Compute per-step input hashes so /whatif re-runs only steps whose inputs changed."""
    evidence_hash = compute_step_hash(
        {
            "idea_id": idea.id,
            "name": idea.name,
            "summary": idea.summary,
            "problem": idea.problem,
            "niche_tags": idea.niche_tags,
            "m6_query": m6_query or "",
        }
    )
    trend_hash = compute_step_hash(
        {
            "idea_id": idea.id,
            "niche_tags": idea.niche_tags,
            "summary": idea.summary,
        }
    )
    scorers_hash = compute_step_hash(
        {
            "evidence_ids": [e.evidence_id for e in evidence],
            "trend_growth": trend_growth,
            "trend_matched": trend_matched,
            "idea": idea.model_dump(mode="json"),
            "profile": profile.model_dump(mode="json"),
        }
    )
    features_hash = compute_step_hash(
        {
            "evidence_ids": [e.evidence_id for e in evidence],
            "estimated_hours": estimated_hours,
            "scorers_hash": scorers_hash,
        }
    )
    return {
        "evidence": evidence_hash,
        "trend": trend_hash,
        "scorers": scorers_hash,
        "features": features_hash,
    }


def _norm_tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]{2,}", text.lower()))


def _name_similarity(a: str, b: str) -> float:
    na = re.sub(r"[^a-z0-9]", "", a.lower())
    nb = re.sub(r"[^a-z0-9]", "", b.lower())
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    return SequenceMatcher(None, na, nb).ratio()


def _feature_similarity(idea: IdeaCard, card: IdeaCard) -> float:
    idea_toks = _norm_tokens(f"{idea.name} {idea.summary} {idea.problem} {idea.customer}")
    card_toks = _norm_tokens(f"{card.name} {card.summary} {card.problem} {card.customer}")
    union = idea_toks | card_toks
    if not union:
        return 0.0
    return len(idea_toks & card_toks) / len(union)


def derive_gate_inputs(
    *,
    idea: IdeaCard,
    m6_evidence: list[EvidenceItem],
    m6_cards: list[IdeaCard],
    scores_by_dim: dict[DimensionName, DimensionScore],
    estimated_hours: float | None,
    estimated_hours_source: str,
    policy: WorkflowPolicyConfig,
) -> tuple[dict[str, Any], dict[str, str]]:
    """Derive explicit M11 gate inputs and per-field provenance without silent defaults."""
    n_sources = len({item.card_id for item in m6_evidence})
    n_platforms = len({item.source for item in m6_evidence})

    sources: dict[str, str] = {
        "n_sources": f"m6_evidence ({n_sources} unique card_id(s))",
        "n_platforms": f"m6_evidence ({n_platforms} unique platform(s))",
        "estimated_hours": (
            estimated_hours_source if estimated_hours is not None else "missing (no silent default)"
        ),
    }

    # risk_blocker: set ONLY when M9 gives a concrete blocker string.
    risk_score = scores_by_dim.get(DimensionName.RISK)
    raw_blocker = risk_score.features.get("risk_blocker") if risk_score else None
    if isinstance(raw_blocker, str) and raw_blocker.strip():
        risk_blocker: str | None = raw_blocker.strip()
        sources["risk_blocker"] = "m9_risk_score.features.risk_blocker"
    else:
        risk_blocker = None
        sources["risk_blocker"] = (
            "none (no concrete M9 risk_blocker string; low risk score alone ignored)"
        )

    # duplicate_product: must be the name of a product existing in M6 evidence;
    # similarity may only propose candidates verified against M6 evidence-backed cards.
    evidence_card_ids = {item.card_id for item in m6_evidence}
    evidence_cards = [
        card for card in m6_cards if card.id in evidence_card_ids and card.id != idea.id
    ]
    by_lower_name = {card.name.strip().lower(): card for card in evidence_cards}
    evidence_quotes_lower = " ".join(item.quote.lower() for item in m6_evidence)

    duplicate_product: str | None = None
    m9_candidate = _extract_m9_duplicate_candidate(scores_by_dim)
    if m9_candidate is not None:
        cand_lower = m9_candidate.lower()
        if cand_lower in by_lower_name:
            matched_card = by_lower_name[cand_lower]
            duplicate_product = matched_card.name
            sources["duplicate_product"] = (
                f"m9_finding verified against M6 evidence card:{matched_card.id}"
            )
        elif cand_lower in evidence_quotes_lower:
            duplicate_product = m9_candidate
            sources["duplicate_product"] = "m9_finding verified verbatim in M6 evidence quotes"
        else:
            sources["duplicate_product"] = (
                f"none (rejected M9 candidate '{m9_candidate}': not present in M6 evidence)"
            )

    if duplicate_product is None and m9_candidate is None:
        best_card: IdeaCard | None = None
        best_score = 0.0
        for card in evidence_cards:
            name_sim = _name_similarity(idea.name, card.name)
            feat_sim = _feature_similarity(idea, card)
            if (
                name_sim >= policy.duplicate_name_threshold
                or feat_sim >= policy.duplicate_similarity_threshold
            ):
                combined = max(name_sim, feat_sim)
                if combined > best_score:
                    best_score = combined
                    best_card = card
        if best_card is not None:
            duplicate_product = best_card.name
            sources["duplicate_product"] = (
                f"m6_evidence_card:{best_card.id} (similarity_candidate={best_score:.2f})"
            )
        else:
            sources["duplicate_product"] = "none (no duplicate product found in M6 evidence)"

    raw_gates: dict[str, Any] = {
        "n_sources": n_sources,
        "n_platforms": n_platforms,
        "estimated_hours": estimated_hours,
        "risk_blocker": risk_blocker,
        "duplicate_product": duplicate_product,
    }
    return raw_gates, sources


def _extract_m9_duplicate_candidate(
    scores_by_dim: dict[DimensionName, DimensionScore],
) -> str | None:
    for dim in (DimensionName.DIFFERENTIATION, DimensionName.COMPETITION):
        score = scores_by_dim.get(dim)
        if score is None:
            continue
        cand = score.features.get("duplicate_product")
        if isinstance(cand, str) and cand.strip():
            return cand.strip()
    return None
