"""Deterministic M11 Verdict Engine (plain Python, zero LLM calls)."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from services.verdict.src.repositories.config_repository import VerdictEngineConfig
from shared.schemas import (
    ALL_DIMENSIONS,
    FIRST_FIVE_DIMENSIONS,
    ChallengeObjection,
    DimensionName,
    DimensionScore,
    GateDecision,
    GateInputs,
    GateResults,
    SensitivitySummary,
    StabilityLabel,
    StudentProfile,
    ThresholdSnapshot,
    Verdict,
    VerdictLabel,
    VerdictRequest,
    VerdictVersions,
    WhatIfRequest,
    WhatIfSuggestion,
)


@dataclass(frozen=True)
class _CoreEval:
    verdict: VerdictLabel
    weighted_score: float
    confidence: float
    gates: GateResults
    gate_reasons: dict[str, str]
    weakest_dimension: DimensionName | None
    verdict_reason: str
    gates_passed: bool


class VerdictEngine:
    """Pure deterministic verdict computation, sensitivity check, and what-if search."""

    def evaluate(self, request: VerdictRequest, base_config: VerdictEngineConfig) -> Verdict:
        """Compute full M11 Verdict for an idea, profile, scores, and optional challenges."""
        cfg, custom_weights = base_config.with_override(request.config)
        weights = custom_weights or cfg.weights[request.profile.goal]
        ordered_scores = self._order_scores(request.scores)

        # Challenges run BEFORE gates and scoring; source/platform counts never change.
        adjusted_scores = self._apply_challenges(ordered_scores, request.challenges, cfg)
        score_map = {s.dimension: s for s in adjusted_scores}

        core = self._evaluate_core(
            score_map=score_map,
            ordered_scores=adjusted_scores,
            weights=weights,
            gate_inputs=request.gate_inputs,
            profile=request.profile,
            cfg=cfg,
        )

        if not core.gates_passed or core.verdict == "INSUFFICIENT_EVIDENCE":
            sensitivity = SensitivitySummary(runs=0, flipped=0, flipped_cases=[])
            stability: StabilityLabel = "STABLE"
            reported_score = 0.0 if not core.gates_passed else round(core.weighted_score, 2)
        else:
            sensitivity = self._run_sensitivity(
                base_verdict=core.verdict,
                score_map=score_map,
                ordered_scores=adjusted_scores,
                weights=weights,
                gate_inputs=request.gate_inputs,
                profile=request.profile,
                cfg=cfg,
            )
            stability = "BORDERLINE" if sensitivity.flipped > 0 else "STABLE"
            reported_score = round(core.weighted_score, 2)

        what_if_suggestions = self._find_what_would_make_go(
            base_core=core,
            base_stability=stability,
            score_map=score_map,
            ordered_scores=adjusted_scores,
            weights=weights,
            gate_inputs=request.gate_inputs,
            profile=request.profile,
            cfg=cfg,
        )

        rubric_tag = ",".join(f"{s.dimension.value}={s.rubric_version}" for s in adjusted_scores)
        return Verdict(
            idea_id=request.idea_id,
            version=request.version,
            run_id=request.run_id,
            verdict=core.verdict,
            stability=stability,
            score=reported_score,
            confidence=round(core.confidence, 4),
            gates=core.gates,
            weights={d.value: float(weights[d]) for d in ALL_DIMENSIONS},
            thresholds=ThresholdSnapshot(
                T_go=cfg.thresholds.T_go,
                T_no=cfg.thresholds.T_no,
                floor=cfg.thresholds.floor,
            ),
            scores=adjusted_scores,
            weakest_dimension=core.weakest_dimension,
            what_would_make_go=what_if_suggestions,
            sensitivity=sensitivity,
            versions=VerdictVersions(
                engine=cfg.versions.engine,
                rubrics=rubric_tag,
                profile_weights=cfg.versions.profile_weights,
            ),
            gate_reasons=core.gate_reasons,
            verdict_reason=core.verdict_reason,
        )

    def evaluate_whatif(
        self, request: WhatIfRequest, base_config: VerdictEngineConfig
    ) -> Verdict:
        """Apply explicit overrides/deltas or the smallest GO change and recompute Verdict."""
        has_explicit_override = bool(
            request.score_overrides
            or request.score_deltas
            or request.estimated_hours_override is not None
        )
        next_version = (
            request.version + 1
            if request.increment_version and (has_explicit_override or request.apply_best_change)
            else request.version
        )

        if has_explicit_override:
            updated_scores = []
            for item in request.scores:
                new_val = item.score
                if item.dimension in request.score_overrides:
                    new_val = request.score_overrides[item.dimension]
                elif item.dimension in request.score_deltas:
                    new_val = max(0.0, min(5.0, item.score + request.score_deltas[item.dimension]))
                updated_scores.append(item.model_copy(update={"score": round(new_val, 6)}))

            updated_gates = request.gate_inputs
            if request.estimated_hours_override is not None:
                updated_gates = request.gate_inputs.model_copy(
                    update={"estimated_hours": request.estimated_hours_override}
                )

            modified = VerdictRequest(
                idea_id=request.idea_id,
                version=next_version,
                run_id=request.run_id,
                scores=updated_scores,
                profile=request.profile,
                gate_inputs=updated_gates,
                challenges=request.challenges,
                config=request.config,
            )
            return self.evaluate(modified, base_config)

        base_verdict = self.evaluate(
            VerdictRequest(
                idea_id=request.idea_id,
                version=request.version,
                run_id=request.run_id,
                scores=request.scores,
                profile=request.profile,
                gate_inputs=request.gate_inputs,
                challenges=request.challenges,
                config=request.config,
            ),
            base_config,
        )

        if request.apply_best_change and base_verdict.what_would_make_go:
            best = base_verdict.what_would_make_go[0]
            if best.target_scores:
                updated_scores = [
                    (
                        s.model_copy(update={"score": best.target_scores[s.dimension]})
                        if s.dimension in best.target_scores
                        else s
                    )
                    for s in base_verdict.scores
                ]
                applied = VerdictRequest(
                    idea_id=request.idea_id,
                    version=next_version,
                    run_id=request.run_id,
                    scores=updated_scores,
                    profile=request.profile,
                    gate_inputs=request.gate_inputs,
                    challenges=[],  # Already applied in base_verdict.scores
                    config=request.config,
                )
                return self.evaluate(applied, base_config)

        return base_verdict

    @staticmethod
    def _order_scores(scores: list[DimensionScore]) -> list[DimensionScore]:
        by_dim = {s.dimension: s for s in scores}
        return [by_dim[d] for d in ALL_DIMENSIONS]

    @staticmethod
    def _apply_challenges(
        scores: list[DimensionScore],
        challenges: list[ChallengeObjection],
        cfg: VerdictEngineConfig,
    ) -> list[DimensionScore]:
        accepted_counts: dict[DimensionName, int] = defaultdict(int)
        for obj in challenges:
            # Unsupported or rejected objections are discarded.
            if obj.accepted and len(obj.evidence_ids) > 0:
                accepted_counts[obj.dimension] += 1

        adjusted: list[DimensionScore] = []
        for item in scores:
            count = accepted_counts[item.dimension]
            if count == 0:
                adjusted.append(item)
                continue
            score_drop = min(
                cfg.challenge.max_score_penalty_per_dimension,
                cfg.challenge.score_penalty_per_objection * count,
            )
            conf_drop = cfg.challenge.confidence_penalty_per_objection * count
            new_score = max(0.0, round(item.score - score_drop, 6))
            new_conf = max(0.0, round(item.confidence - conf_drop, 6))
            adjusted.append(item.model_copy(update={"score": new_score, "confidence": new_conf}))
        return adjusted

    def _evaluate_core(
        self,
        score_map: dict[DimensionName, DimensionScore],
        ordered_scores: list[DimensionScore],
        weights: dict[DimensionName, float],
        gate_inputs: GateInputs,
        profile: StudentProfile,
        cfg: VerdictEngineConfig,
    ) -> _CoreEval:
        gates, gate_reasons = self._evaluate_gates(
            score_map=score_map,
            ordered_scores=ordered_scores,
            gate_inputs=gate_inputs,
            profile=profile,
            cfg=cfg,
        )

        weighted_score = sum(weights[d] * score_map[d].score for d in ALL_DIMENSIONS) / 5.0
        mean_conf = sum(s.confidence for s in ordered_scores) / len(ordered_scores)
        source_factor = min(1.0, gate_inputs.n_sources / cfg.confidence.source_norm)
        confidence = (
            cfg.confidence.dimension_weight * mean_conf
            + cfg.confidence.source_weight * source_factor
        )

        # Hard gate failures decide the verdict first (Figure 4 order).
        if gates.evidence == "fail":
            return _CoreEval(
                verdict="INSUFFICIENT_EVIDENCE",
                weighted_score=weighted_score,
                confidence=confidence,
                gates=gates,
                gate_reasons=gate_reasons,
                weakest_dimension=self._pick_weakest(score_map, weights, []),
                verdict_reason=f"Evidence gate failed: {gate_reasons['evidence']}",
                gates_passed=False,
            )
        if gates.feasibility == "fail":
            return _CoreEval(
                verdict="NO-GO",
                weighted_score=weighted_score,
                confidence=confidence,
                gates=gates,
                gate_reasons=gate_reasons,
                weakest_dimension=DimensionName.FEASIBILITY,
                verdict_reason=f"Feasibility gate failed: {gate_reasons['feasibility']}",
                gates_passed=False,
            )
        if gates.risk == "fail":
            return _CoreEval(
                verdict="NO-GO",
                weighted_score=weighted_score,
                confidence=confidence,
                gates=gates,
                gate_reasons=gate_reasons,
                weakest_dimension=DimensionName.RISK,
                verdict_reason=f"Risk gate failed: {gate_reasons['risk']}",
                gates_passed=False,
            )
        if gates.duplicate == "fail":
            return _CoreEval(
                verdict="NO-GO",
                weighted_score=weighted_score,
                confidence=confidence,
                gates=gates,
                gate_reasons=gate_reasons,
                weakest_dimension=DimensionName.DIFFERENTIATION,
                verdict_reason=f"Duplicate gate failed: {gate_reasons['duplicate']}",
                gates_passed=False,
            )

        if round(confidence, 6) < cfg.confidence.min_confidence:
            return _CoreEval(
                verdict="INSUFFICIENT_EVIDENCE",
                weighted_score=weighted_score,
                confidence=confidence,
                gates=gates,
                gate_reasons=gate_reasons,
                weakest_dimension=self._pick_weakest(score_map, weights, []),
                verdict_reason=(
                    f"Overall confidence {confidence:.2f} is below minimum "
                    f"{cfg.confidence.min_confidence:.2f}"
                ),
                gates_passed=True,
            )

        verdict_label, floor_breaches, reason = self._classify_threshold_verdict(
            weighted_score=weighted_score,
            score_map=score_map,
            cfg=cfg,
        )
        weakest = self._pick_weakest(score_map, weights, floor_breaches)
        return _CoreEval(
            verdict=verdict_label,
            weighted_score=weighted_score,
            confidence=confidence,
            gates=gates,
            gate_reasons=gate_reasons,
            weakest_dimension=weakest,
            verdict_reason=reason,
            gates_passed=True,
        )

    @staticmethod
    def _evaluate_gates(
        score_map: dict[DimensionName, DimensionScore],
        ordered_scores: list[DimensionScore],
        gate_inputs: GateInputs,
        profile: StudentProfile,
        cfg: VerdictEngineConfig,
    ) -> tuple[GateResults, dict[str, str]]:
        gate_reasons: dict[str, str] = {}

        # 1. Evidence gate: source/platform coverage + non-empty evidence_ids on every dimension.
        evidence_failures: list[str] = []
        if cfg.gates.evidence.require_dimension_evidence_ids:
            missing_dims = [s.dimension.value for s in ordered_scores if len(s.evidence_ids) == 0]
            if missing_dims:
                evidence_failures.append(
                    f"Missing evidence_ids for dimension(s): {', '.join(missing_dims)}"
                )
        if (
            gate_inputs.n_sources < cfg.gates.evidence.min_sources
            or gate_inputs.n_platforms < cfg.gates.evidence.min_platforms
        ):
            evidence_failures.append(
                f"Found {gate_inputs.n_sources} source(s) across {gate_inputs.n_platforms} "
                f"platform(s); require at least {cfg.gates.evidence.min_sources} sources on "
                f"{cfg.gates.evidence.min_platforms} platforms"
            )
        evidence_decision: GateDecision = "fail" if evidence_failures else "pass"
        if evidence_failures:
            gate_reasons["evidence"] = "; ".join(evidence_failures)

        # 2. Feasibility gate: hours_per_week is per person by default (configured in verdict.yaml).
        multiplier = profile.team_size if cfg.gates.feasibility.hours_per_week_is_per_person else 1
        available_hours = profile.hours_per_week * profile.weeks_available * multiplier
        if gate_inputs.estimated_hours > available_hours:
            feasibility_decision: GateDecision = "fail"
            gap = round(gate_inputs.estimated_hours - available_hours, 2)
            gate_reasons["feasibility"] = (
                f"Estimated {gate_inputs.estimated_hours:.1f}h exceeds available "
                f"{available_hours:.1f}h (gap: {gap:.1f}h)"
            )
        else:
            feasibility_decision = "pass"

        # 3. Risk gate: named legal or safety blocker.
        blocker = (gate_inputs.risk_blocker or "").strip()
        if blocker:
            risk_decision: GateDecision = "fail"
            gate_reasons["risk"] = f"Legal or safety blocker: {blocker}"
        else:
            risk_decision = "pass"

        # 4. Duplicate gate: existing same-user product unless differentiation >= threshold.
        dup_product = (gate_inputs.duplicate_product or "").strip()
        diff_score = score_map[DimensionName.DIFFERENTIATION].score
        if dup_product and diff_score < cfg.gates.duplicate.min_differentiation_bypass:
            duplicate_decision: GateDecision = "fail"
            gate_reasons["duplicate"] = (
                f"Duplicate of existing product '{dup_product}' with differentiation "
                f"{diff_score:.2f} < {cfg.gates.duplicate.min_differentiation_bypass:.2f}"
            )
        else:
            duplicate_decision = "pass"

        gates = GateResults(
            evidence=evidence_decision,
            feasibility=feasibility_decision,
            risk=risk_decision,
            duplicate=duplicate_decision,
        )
        return gates, gate_reasons

    @staticmethod
    def _classify_threshold_verdict(
        weighted_score: float,
        score_map: dict[DimensionName, DimensionScore],
        cfg: VerdictEngineConfig,
    ) -> tuple[VerdictLabel, list[DimensionName], str]:
        score_cmp = round(weighted_score, 6)
        floor_breaches = [
            d
            for d in FIRST_FIVE_DIMENSIONS
            if round(score_map[d].score, 6) < cfg.thresholds.floor
        ]

        if score_cmp < cfg.thresholds.T_no:
            return (
                "NO-GO",
                floor_breaches,
                f"Weighted score {weighted_score:.2f} is below T_no ({cfg.thresholds.T_no:.1f})",
            )
        if score_cmp < cfg.thresholds.T_go:
            return (
                "PIVOT",
                floor_breaches,
                f"Weighted score {weighted_score:.2f} is between T_no ({cfg.thresholds.T_no:.1f}) "
                f"and T_go ({cfg.thresholds.T_go:.1f})",
            )
        if floor_breaches:
            breached_names = ", ".join(d.value for d in floor_breaches)
            return (
                "PIVOT",
                floor_breaches,
                f"Dimension(s) below floor ({cfg.thresholds.floor:.1f}): {breached_names}",
            )
        return (
            "GO",
            [],
            f"Weighted score {weighted_score:.2f} >= T_go ({cfg.thresholds.T_go:.1f}) and all "
            "gates/floors passed",
        )

    @staticmethod
    def _pick_weakest(
        score_map: dict[DimensionName, DimensionScore],
        weights: dict[DimensionName, float],
        floor_breaches: list[DimensionName],
    ) -> DimensionName:
        pool = floor_breaches if floor_breaches else list(ALL_DIMENSIONS)
        return min(
            pool,
            key=lambda d: (score_map[d].score, -weights[d], ALL_DIMENSIONS.index(d)),
        )

    def _run_sensitivity(
        self,
        base_verdict: VerdictLabel,
        score_map: dict[DimensionName, DimensionScore],
        ordered_scores: list[DimensionScore],
        weights: dict[DimensionName, float],
        gate_inputs: GateInputs,
        profile: StudentProfile,
        cfg: VerdictEngineConfig,
    ) -> SensitivitySummary:
        runs = 0
        flipped_cases: list[str] = []
        pct = cfg.sensitivity.weight_delta_pct

        # 12 weight runs: each of 6 weights +/- 20%, redistributing delta proportionally.
        for dim in ALL_DIMENSIONS:
            for sign in (1.0, -1.0):
                runs += 1
                perturbed_weights = self._perturb_weights(weights, dim, sign * pct)
                perturbed_score = (
                    sum(perturbed_weights[d] * score_map[d].score for d in ALL_DIMENSIONS) / 5.0
                )
                perturbed_verdict, _, _ = self._classify_threshold_verdict(
                    weighted_score=perturbed_score,
                    score_map=score_map,
                    cfg=cfg,
                )
                if perturbed_verdict != base_verdict:
                    tag = f"+{int(pct * 100)}%" if sign > 0 else f"-{int(pct * 100)}%"
                    flipped_cases.append(f"weight:{dim.value}:{tag}->{perturbed_verdict}")

        # 2 score runs: least confident dimension +/- 1.0 (clamped to [0, 5]), full re-evaluation.
        least_confident = min(
            ordered_scores,
            key=lambda s: (s.confidence, -weights[s.dimension], ALL_DIMENSIONS.index(s.dimension)),
        )
        delta_s = cfg.sensitivity.score_delta
        for sign in (1.0, -1.0):
            runs += 1
            new_val = max(0.0, min(5.0, round(least_confident.score + sign * delta_s, 6)))
            perturbed_map = {
                d: (
                    score_map[d].model_copy(update={"score": new_val})
                    if d == least_confident.dimension
                    else score_map[d]
                )
                for d in ALL_DIMENSIONS
            }
            perturbed_ordered = [perturbed_map[d] for d in ALL_DIMENSIONS]
            perturbed_core = self._evaluate_core(
                score_map=perturbed_map,
                ordered_scores=perturbed_ordered,
                weights=weights,
                gate_inputs=gate_inputs,
                profile=profile,
                cfg=cfg,
            )
            if perturbed_core.verdict != base_verdict:
                tag = f"+{delta_s:.1f}" if sign > 0 else f"-{delta_s:.1f}"
                flipped_cases.append(
                    f"score:{least_confident.dimension.value}:{tag}->{perturbed_core.verdict}"
                )

        return SensitivitySummary(
            runs=runs,
            flipped=len(flipped_cases),
            flipped_cases=flipped_cases,
        )

    @staticmethod
    def _perturb_weights(
        weights: dict[DimensionName, float],
        target: DimensionName,
        rel_delta: float,
    ) -> dict[DimensionName, float]:
        new_target = weights[target] * (1.0 + rel_delta)
        freed = weights[target] - new_target
        other_sum = sum(weights[d] for d in ALL_DIMENSIONS if d != target)
        if other_sum <= 0:
            return dict(weights)
        return {
            d: (new_target if d == target else weights[d] + freed * (weights[d] / other_sum))
            for d in ALL_DIMENSIONS
        }

    def _find_what_would_make_go(
        self,
        base_core: _CoreEval,
        base_stability: StabilityLabel,
        score_map: dict[DimensionName, DimensionScore],
        ordered_scores: list[DimensionScore],
        weights: dict[DimensionName, float],
        gate_inputs: GateInputs,
        profile: StudentProfile,
        cfg: VerdictEngineConfig,
    ) -> list[WhatIfSuggestion]:
        if base_core.verdict == "GO" and base_stability == "STABLE":
            return []

        # Score changes alone cannot resolve evidence/feasibility/risk blockers or low confidence.
        if (
            base_core.gates.evidence == "fail"
            or base_core.gates.feasibility == "fail"
            or base_core.gates.risk == "fail"
            or base_core.verdict == "INSUFFICIENT_EVIDENCE"
        ):
            return []

        require_stable = base_core.verdict == "GO" and base_stability == "BORDERLINE"
        step = cfg.whatif.score_step

        def meets_target(
            cand_map: dict[DimensionName, DimensionScore],
        ) -> tuple[bool, float, VerdictLabel, StabilityLabel]:
            cand_ordered = [cand_map[d] for d in ALL_DIMENSIONS]
            cand_core = self._evaluate_core(
                score_map=cand_map,
                ordered_scores=cand_ordered,
                weights=weights,
                gate_inputs=gate_inputs,
                profile=profile,
                cfg=cfg,
            )
            if not cand_core.gates_passed or cand_core.verdict != "GO":
                return False, round(cand_core.weighted_score, 2), cand_core.verdict, "STABLE"
            cand_sens = self._run_sensitivity(
                base_verdict=cand_core.verdict,
                score_map=cand_map,
                ordered_scores=cand_ordered,
                weights=weights,
                gate_inputs=gate_inputs,
                profile=profile,
                cfg=cfg,
            )
            cand_stab: StabilityLabel = "BORDERLINE" if cand_sens.flipped > 0 else "STABLE"
            ok = cand_stab == "STABLE" if require_stable else True
            return ok, round(cand_core.weighted_score, 2), cand_core.verdict, cand_stab

        # 1. Search single-dimension score increases in configured steps to find genuine minimum.
        candidates: list[tuple[float, int, float, int, WhatIfSuggestion]] = []
        for dim in ALL_DIMENSIONS:
            orig = score_map[dim].score
            if orig >= 5.0:
                continue
            max_steps = int(round((5.0 - orig) / step)) + 2
            seen_vals: set[float] = set()
            for k in range(1, max_steps + 1):
                cand_val = min(5.0, round(orig + k * step, 4))
                if cand_val in seen_vals or cand_val <= orig:
                    continue
                seen_vals.add(cand_val)
                cand_map = {
                    d: (
                        score_map[d].model_copy(update={"score": cand_val})
                        if d == dim
                        else score_map[d]
                    )
                    for d in ALL_DIMENSIONS
                }
                ok, new_score, new_verdict, new_stab = meets_target(cand_map)
                if ok:
                    delta = round(cand_val - orig, 4)
                    suggestion = WhatIfSuggestion(
                        change=f"Raise {dim.value} from {orig:.1f} to {cand_val:.1f}",
                        new_score=new_score,
                        new_verdict=new_verdict,
                        dimension=dim,
                        delta=delta,
                        new_dimension_score=round(cand_val, 4),
                        new_stability=new_stab,
                        target_scores={dim: round(cand_val, 4)},
                    )
                    candidates.append(
                        (
                            delta,
                            0 if new_stab == "STABLE" else 1,
                            -new_score,
                            ALL_DIMENSIONS.index(dim),
                            suggestion,
                        )
                    )
                    break

        if candidates:
            candidates.sort(key=lambda item: (item[0], item[1], item[2], item[3]))
            return [item[4] for item in candidates[: cfg.whatif.max_suggestions]]

        # 2. Fallback if no single dimension suffices: raise floors/duplicate gate, then max weight.
        working_map = dict(score_map)
        for dim in FIRST_FIVE_DIMENSIONS:
            if working_map[dim].score < cfg.thresholds.floor:
                working_map[dim] = working_map[dim].model_copy(
                    update={"score": cfg.thresholds.floor}
                )
        if (
            gate_inputs.duplicate_product
            and working_map[DimensionName.DIFFERENTIATION].score
            < cfg.gates.duplicate.min_differentiation_bypass
        ):
            working_map[DimensionName.DIFFERENTIATION] = working_map[
                DimensionName.DIFFERENTIATION
            ].model_copy(update={"score": cfg.gates.duplicate.min_differentiation_bypass})

        ok, new_score, new_verdict, new_stab = meets_target(working_map)
        while not ok:
            improvable = [d for d in ALL_DIMENSIONS if working_map[d].score < 5.0]
            if not improvable:
                break
            best_dim = max(
                improvable,
                key=lambda d: (weights[d], -ALL_DIMENSIONS.index(d)),
            )
            next_val = min(5.0, round(working_map[best_dim].score + step, 4))
            working_map[best_dim] = working_map[best_dim].model_copy(update={"score": next_val})
            ok, new_score, new_verdict, new_stab = meets_target(working_map)

        if not ok:
            return []

        changed_parts = [
            f"{d.value} {score_map[d].score:.1f}->{working_map[d].score:.1f}"
            for d in ALL_DIMENSIONS
            if working_map[d].score > score_map[d].score
        ]
        total_delta = round(
            sum(working_map[d].score - score_map[d].score for d in ALL_DIMENSIONS), 4
        )
        changed_scores = {
            d: round(working_map[d].score, 4)
            for d in ALL_DIMENSIONS
            if working_map[d].score > score_map[d].score
        }
        return [
            WhatIfSuggestion(
                change="Raise " + ", ".join(changed_parts),
                new_score=new_score,
                new_verdict=new_verdict,
                delta=total_delta,
                new_stability=new_stab,
                target_scores=changed_scores,
            )
        ]
