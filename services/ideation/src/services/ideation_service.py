"""M8 Ideation orchestrator running Ideator -> Gap Analyst -> Skeptic debate loop."""

from __future__ import annotations

import logging

from prompts.loader import PromptAgentName, PromptLoader, PromptSpec
from services.ideation.src.clients import (
    FallbackModelClient,
    IdeationModelClient,
    M6Client,
    M7Client,
    M12Client,
    M13Client,
)
from services.ideation.src.repositories import IdeationConfig, MetricsRepository
from services.ideation.src.services.agent_runner import (
    AgentRunner,
    StepCounter,
    utc_now_iso,
)
from services.ideation.src.services.duplicate_detector import find_duplicate_product
from shared.guardrails.sanitizer import sanitize_evidence
from shared.schemas import (
    ApprovalCheckRequest,
    BudgetConfig,
    ChallengeCheckRequest,
    ClaimCheckRequest,
    ClaimInput,
    DroppedIdea,
    EvidenceItem,
    GapAnalystOutput,
    GenerateRequest,
    GenerateResponse,
    IdeaCard,
    IdeatorOutput,
    IdeatorProposalItem,
    NicheGap,
    ProposedIdea,
    SkepticObjectionInput,
    SkepticObjectionItem,
    SkepticOutput,
    StoppedReason,
    TraceRecord,
)

logger = logging.getLogger(__name__)


class IdeationService:
    """Runs bounded M8 debate loop with M6/M7/M12/M13 grounding and budget checks."""

    def __init__(
        self,
        *,
        config: IdeationConfig,
        prompts: dict[PromptAgentName, PromptSpec],
        metrics: MetricsRepository,
        m6: M6Client,
        m7: M7Client,
        m12: M12Client,
        m13: M13Client,
        primary_model: IdeationModelClient,
        fallback_model: FallbackModelClient | None = None,
        budget: BudgetConfig | None = None,
    ) -> None:
        self._config = config
        self._budget = budget
        self._prompts = prompts
        self._metrics = metrics
        self._m6 = m6
        self._m7 = m7
        self._m12 = m12
        self._m13 = m13
        self._runner = AgentRunner(
            config=config,
            metrics=metrics,
            primary_model=primary_model,
            fallback_model=fallback_model,
            m13=m13,
        )

    @classmethod
    def load_prompts_for_config(
        cls, config: IdeationConfig, loader: PromptLoader
    ) -> dict[PromptAgentName, PromptSpec]:
        return loader.load_all(versions=config.prompts.versions)

    async def generate(self, request: GenerateRequest) -> GenerateResponse:
        """Execute steps 3-6 debate loop capped at max_rounds and M12 budget."""
        steps = StepCounter(start=1)
        cards, evidence, gaps = await self._fetch_context(request, steps)

        sanitized = sanitize_evidence(
            evidence,
            strip_instruction_like_text=self._config.guardrails.strip_instruction_like_text,
            delimit_untrusted_data=self._config.guardrails.delimit_untrusted_data,
        )
        if sanitized.flags:
            self._metrics.inc("ideation_blocked_injections_total", len(sanitized.flags))
            await self._emit_trace(
                TraceRecord(
                    run_id=request.run_id,
                    step_id=steps.next_id(),
                    parent_step=None,
                    agent="ideation_sanitizer",
                    kind="decision",
                    input={"evidence_count": len(evidence)},
                    output={"injection_flags": sanitized.flags},
                    error=f"Neutralized {len(sanitized.flags)} evidence injection(s)",
                    ts=utc_now_iso(),
                )
            )

        valid_evidence_ids = {item.evidence_id for item in sanitized.items} | {
            cid for gap in gaps for cid in gap.card_ids
        }
        evidence_by_id = {item.evidence_id: item for item in sanitized.items}

        multiplier = (
            request.profile.team_size if self._config.debate.hours_per_week_is_per_person else 1
        )
        available_hours = (
            request.profile.hours_per_week * request.profile.weeks_available * multiplier
        )

        surviving_map: dict[str, ProposedIdea] = {}
        dropped_ideas: list[DroppedIdea] = []
        dirty_idea_ids: set[str] = set()
        seen_objections: set[tuple[str, str, str]] = set()

        rounds_used = 0
        current_cost = 0.0
        current_steps = len(steps.trace_ids)
        current_tokens = 0
        current_pages = len(evidence)
        stopped_reason: StoppedReason = "max_rounds_reached"
        approval_cost_usd: float | None = None
        exceeded_limits: list[str] = []

        for round_num in range(1, self._config.debate.max_rounds + 1):
            # In rounds 2+, skip Ideator if no ideas need refinement -> early convergence.
            if round_num > 1 and not dirty_idea_ids:
                stopped_reason = "converged"
                break

            approval = await self._m12.check_approval(
                ApprovalCheckRequest(
                    run_id=request.run_id,
                    current_cost_usd=current_cost,
                    current_steps=current_steps,
                    current_tokens=current_tokens,
                    current_pages=current_pages,
                    estimated_next_cost_usd=self._config.debate.estimated_cost_per_round_usd,
                    estimated_next_steps=self._config.debate.estimated_steps_per_round,
                    estimated_next_tokens=self._config.debate.estimated_tokens_per_round,
                    budget=self._budget,
                ),
                timeout_s=self._config.clients.m12.timeout_s,
            )
            await self._emit_trace(
                TraceRecord(
                    run_id=request.run_id,
                    step_id=steps.next_id(),
                    parent_step=None,
                    agent="ideation_budget_gate",
                    kind="decision",
                    input={"round_num": round_num, "current_cost_usd": current_cost},
                    output=approval.model_dump(mode="json"),
                    cost_usd=current_cost,
                    error=approval.reason if approval.decision == "require_approval" else None,
                    ts=utc_now_iso(),
                )
            )
            if approval.decision == "require_approval":
                self._metrics.inc("ideation_budget_stops_total")
                stopped_reason = "budget_approval_required"
                approval_cost_usd = approval.projected_cost_usd
                exceeded_limits = approval.exceeded_limits
                break

            rounds_used = round_num
            round_changed = False
            next_dirty: set[str] = set()

            # Step 3: Ideator (Round 1 = all proposals; Rounds 2+ = only dirty ideas).
            ideas_to_refine = (
                [surviving_map[iid].model_dump(mode="json") for iid in sorted(dirty_idea_ids)]
                if round_num > 1
                else []
            )
            ideator_payload = {
                "round_num": round_num,
                "niche": request.niche or "general",
                "profile": request.profile.model_dump(mode="json"),
                "gaps": [g.model_dump(mode="json") for g in gaps],
                "ideas_to_refine": ideas_to_refine,
                "valid_evidence_ids": sorted(valid_evidence_ids),
                "evidence_block": sanitized.prompt_block,
            }
            ideator_out, _, tok_used, ideator_step = await self._runner.run_agent(
                run_id=request.run_id,
                prompt=self._prompts["ideator"],
                payload=ideator_payload,
                output_schema=IdeatorOutput,
                steps=steps,
            )
            current_tokens += tok_used
            if ideator_out is None:
                stopped_reason = "model_fallback_exhausted"
                break

            for raw_item in ideator_out.ideas[: self._config.debate.max_ideas_per_round]:
                self._metrics.inc("ideation_ideas_proposed_total")
                accepted, drop = self._validate_proposal(
                    raw_item=raw_item,
                    existing_map=surviving_map,
                    cards=cards,
                    valid_evidence_ids=valid_evidence_ids,
                    available_hours=available_hours,
                )
                if drop is not None:
                    dropped_ideas.append(drop)
                    self._metrics.inc("ideation_ideas_dropped_total")
                    if drop.stage == "duplicate_check":
                        self._metrics.inc("ideation_duplicates_rejected_total")
                    await self._emit_trace(
                        TraceRecord(
                            run_id=request.run_id,
                            step_id=steps.next_id(),
                            parent_step=ideator_step,
                            agent="ideation_guardrails",
                            kind="decision",
                            input={"idea_id": drop.idea_id, "name": drop.name},
                            output=drop.model_dump(mode="json"),
                            prompt_version=self._prompts["ideator"].version_string,
                            error=drop.reason,
                            ts=utc_now_iso(),
                        )
                    )
                    round_changed = True
                elif accepted is not None:
                    prev = surviving_map.get(accepted.idea_id)
                    if prev is None or prev.model_dump() != accepted.model_dump():
                        surviving_map[accepted.idea_id] = accepted
                        next_dirty.add(accepted.idea_id)
                        round_changed = True

            if not surviving_map:
                stopped_reason = "no_candidates"
                break

            # Step 4: Gap Analyst enriches surviving ideas with cited complaints/missing features.
            gap_payload = {
                "round_num": round_num,
                "ideas": [idea.model_dump(mode="json") for idea in surviving_map.values()],
                "valid_evidence_ids": sorted(valid_evidence_ids),
                "evidence_block": sanitized.prompt_block,
            }
            gap_out, _, tok_used, _ = await self._runner.run_agent(
                run_id=request.run_id,
                prompt=self._prompts["gap_analyst"],
                payload=gap_payload,
                output_schema=GapAnalystOutput,
                steps=steps,
                parent_step=ideator_step,
            )
            current_tokens += tok_used
            if gap_out is not None:
                for enrich in gap_out.enrichments:
                    if enrich.idea_id not in surviving_map:
                        continue
                    grounded = [eid for eid in enrich.evidence_ids if eid in valid_evidence_ids]
                    if not grounded:
                        continue
                    idea = surviving_map[enrich.idea_id]
                    merged_complaints = list(dict.fromkeys([*idea.complaints, *enrich.complaints]))
                    merged_missing = list(
                        dict.fromkeys([*idea.missing_features, *enrich.missing_features])
                    )
                    merged_eids = list(dict.fromkeys([*idea.evidence_ids, *grounded]))
                    if (
                        merged_complaints != idea.complaints
                        or merged_missing != idea.missing_features
                        or merged_eids != idea.evidence_ids
                    ):
                        surviving_map[enrich.idea_id] = idea.model_copy(
                            update={
                                "complaints": merged_complaints,
                                "missing_features": merged_missing,
                                "evidence_ids": merged_eids,
                            }
                        )
                        next_dirty.add(enrich.idea_id)
                        round_changed = True

            # Step 5 & 6: Skeptic objections checked via M12 /check and /challenge.
            skeptic_payload = {
                "round_num": round_num,
                "profile": request.profile.model_dump(mode="json"),
                "ideas": [idea.model_dump(mode="json") for idea in surviving_map.values()],
                "valid_evidence_ids": sorted(valid_evidence_ids),
                "evidence_block": sanitized.prompt_block,
            }
            skeptic_out, _, tok_used, skeptic_step = await self._runner.run_agent(
                run_id=request.run_id,
                prompt=self._prompts["skeptic"],
                payload=skeptic_payload,
                output_schema=SkepticOutput,
                steps=steps,
            )
            current_tokens += tok_used

            if skeptic_out is not None and skeptic_out.objections:
                new_objs: list[SkepticObjectionItem] = []
                for obj in skeptic_out.objections:
                    if obj.idea_id not in surviving_map:
                        continue
                    key = (obj.idea_id, obj.dimension.value, obj.claim)
                    if key not in seen_objections:
                        seen_objections.add(key)
                        new_objs.append(obj)

                if new_objs:
                    critic_evidence = self._build_critic_evidence(
                        sanitized.items, gaps, evidence_by_id
                    )
                    accepted_flags = await self._verify_objections_with_m12(
                        run_id=request.run_id,
                        objections=new_objs,
                        evidence=critic_evidence,
                        steps=steps,
                        parent_step=skeptic_step,
                    )
                    for obj, accepted_by_m12 in zip(new_objs, accepted_flags, strict=True):
                        if not accepted_by_m12:
                            continue
                        if obj.idea_id not in surviving_map:
                            continue
                        if obj.fatal:
                            defeated = surviving_map.pop(obj.idea_id)
                            next_dirty.discard(obj.idea_id)
                            dropped_ideas.append(
                                DroppedIdea(
                                    idea_id=defeated.idea_id,
                                    name=defeated.name,
                                    reason=(
                                        f"Defeated by Skeptic ({obj.dimension.value}): {obj.claim}"
                                    ),
                                    stage="skeptic",
                                    evidence_ids=obj.evidence_ids,
                                )
                            )
                            self._metrics.inc("ideation_ideas_dropped_total")
                            round_changed = True
                        else:
                            idea = surviving_map[obj.idea_id]
                            caveat = f"[{obj.dimension.value}] {obj.claim}"
                            if caveat not in idea.caveats:
                                surviving_map[obj.idea_id] = idea.model_copy(
                                    update={"caveats": [*idea.caveats, caveat]}
                                )
                                next_dirty.add(obj.idea_id)
                                round_changed = True

            current_cost = round(
                current_cost + self._config.debate.estimated_cost_per_round_usd, 6
            )
            current_steps = len(steps.trace_ids)
            dirty_idea_ids = next_dirty

            if not surviving_map:
                stopped_reason = "no_candidates"
                break
            if not round_changed:
                stopped_reason = "converged"
                break

        surviving_list = list(surviving_map.values())
        self._metrics.inc("ideation_runs_total")
        self._metrics.inc("ideation_ideas_survived_total", len(surviving_list))

        return GenerateResponse(
            run_id=request.run_id,
            surviving_ideas=surviving_list,
            dropped_ideas=dropped_ideas,
            rounds_used=rounds_used,
            stopped_reason=stopped_reason,
            approval_cost_usd=approval_cost_usd,
            exceeded_limits=exceeded_limits,
            trace_ids=steps.trace_ids,
            injection_flags=sanitized.flags,
        )

    async def _fetch_context(
        self, request: GenerateRequest, steps: StepCounter
    ) -> tuple[list[IdeaCard], list[EvidenceItem], list[NicheGap]]:
        cards = (
            list(request.cards)
            if request.cards is not None
            else await self._m6.fetch_cards(
                request.niche or "*",
                {"niche": request.niche} if request.niche else None,
                timeout_s=self._config.clients.m6.timeout_s,
            )
        )
        evidence = await self._m6.search_evidence(
            request.niche or " ".join(request.profile.interests) or "*",
            {"niche": request.niche} if request.niche else None,
            timeout_s=self._config.clients.m6.timeout_s,
        )
        gaps = (
            list(request.gaps)
            if request.gaps is not None
            else await self._m7.get_gaps(timeout_s=self._config.clients.m7.timeout_s)
        )
        if request.niche:
            niche_lower = request.niche.strip().lower()
            filtered_gaps = [
                g
                for g in gaps
                if niche_lower in g.niche_name.lower() or niche_lower in g.title.lower()
            ]
            if filtered_gaps:
                gaps = filtered_gaps

        await self._emit_trace(
            TraceRecord(
                run_id=request.run_id,
                step_id=steps.next_id(),
                parent_step=None,
                agent="ideation_context_loader",
                kind="tool_call",
                tool="fetch_m6_m7_context",
                input={"niche": request.niche},
                output={"cards": len(cards), "evidence": len(evidence), "gaps": len(gaps)},
                ts=utc_now_iso(),
            )
        )
        return cards, evidence, gaps

    def _validate_proposal(
        self,
        *,
        raw_item: IdeatorProposalItem,
        existing_map: dict[str, ProposedIdea],
        cards: list[IdeaCard],
        valid_evidence_ids: set[str],
        available_hours: float,
    ) -> tuple[ProposedIdea | None, DroppedIdea | None]:
        raw_ids = list(dict.fromkeys(raw_item.evidence_ids))
        if not raw_ids:
            return None, DroppedIdea(
                idea_id=raw_item.idea_id,
                name=raw_item.name,
                reason="Rejected: idea has no cited evidence_ids",
                stage="evidence_check",
                evidence_ids=[],
            )

        invented = [eid for eid in raw_ids if eid not in valid_evidence_ids]
        if invented:
            return None, DroppedIdea(
                idea_id=raw_item.idea_id,
                name=raw_item.name,
                reason=f"Rejected: idea cites invented evidence_id(s): {', '.join(invented)}",
                stage="evidence_check",
                evidence_ids=raw_ids,
            )

        if raw_item.estimated_hours > available_hours:
            return None, DroppedIdea(
                idea_id=raw_item.idea_id,
                name=raw_item.name,
                reason=(
                    f"Rejected: estimated effort {raw_item.estimated_hours:.1f}h exceeds "
                    f"student available hours {available_hours:.1f}h"
                ),
                stage="hours_check",
                evidence_ids=raw_ids,
            )

        dup = find_duplicate_product(
            raw_item,
            cards,
            name_threshold=self._config.debate.duplicate_name_threshold,
            similarity_threshold=self._config.debate.duplicate_similarity_threshold,
        )
        if dup is not None:
            return None, DroppedIdea(
                idea_id=raw_item.idea_id,
                name=raw_item.name,
                reason=(
                    f"Rejected: duplicate of existing product '{dup.matched_product_name}' "
                    f"(name_sim={dup.name_similarity:.2f}, "
                    f"feature_sim={dup.feature_similarity:.2f})"
                ),
                stage="duplicate_check",
                evidence_ids=raw_ids,
            )

        prev = existing_map.get(raw_item.idea_id)
        return (
            ProposedIdea(
                idea_id=raw_item.idea_id,
                name=raw_item.name,
                summary=raw_item.summary,
                problem=raw_item.problem,
                customer=raw_item.customer,
                features=raw_item.features,
                niche_tags=raw_item.niche_tags,
                estimated_hours=raw_item.estimated_hours,
                evidence_ids=raw_ids,
                complaints=prev.complaints if prev else [],
                missing_features=prev.missing_features if prev else [],
                caveats=prev.caveats if prev else [],
            ),
            None,
        )

    @staticmethod
    def _build_critic_evidence(
        items: list[EvidenceItem],
        gaps: list[NicheGap],
        evidence_by_id: dict[str, EvidenceItem],
    ) -> list[EvidenceItem]:
        combined = list(items)
        for gap in gaps:
            for cid in gap.card_ids:
                if cid not in evidence_by_id:
                    combined.append(
                        EvidenceItem(
                            evidence_id=cid,
                            card_id=cid,
                            quote=f"{gap.title}. {gap.demand_signal}",
                            source="analyst",
                            url="https://internal.analyst/gaps",
                            retrieved_at=utc_now_iso(),
                        )
                    )
        return combined

    async def _verify_objections_with_m12(
        self,
        *,
        run_id: str,
        objections: list[SkepticObjectionItem],
        evidence: list[EvidenceItem],
        steps: StepCounter,
        parent_step: int | None,
    ) -> list[bool]:
        claims = [
            ClaimInput(
                claim_id=f"{obj.idea_id}_{idx}",
                claim=obj.claim,
                evidence_ids=obj.evidence_ids,
            )
            for idx, obj in enumerate(objections)
        ]
        check_resp = await self._m12.check_claims(
            ClaimCheckRequest(run_id=run_id, claims=claims, evidence=evidence, use_judge=False),
            timeout_s=self._config.clients.m12.timeout_s,
        )
        challenge_resp = await self._m12.review_challenges(
            ChallengeCheckRequest(
                run_id=run_id,
                objections=[
                    SkepticObjectionInput(
                        dimension=obj.dimension,
                        claim=obj.claim,
                        evidence_ids=obj.evidence_ids,
                    )
                    for obj in objections
                ],
                evidence=evidence,
                use_judge=False,
            ),
            timeout_s=self._config.clients.m12.timeout_s,
        )
        accepted = [
            c.supported and ch.accepted
            for c, ch in zip(check_resp.results, challenge_resp.objections, strict=True)
        ]
        await self._emit_trace(
            TraceRecord(
                run_id=run_id,
                step_id=steps.next_id(),
                parent_step=parent_step,
                agent="skeptic_critic_review",
                kind="tool_call",
                tool="m12_check_and_challenge",
                input={"objections": len(objections)},
                output={"accepted_count": sum(1 for a in accepted if a)},
                prompt_version=self._prompts["skeptic"].version_string,
                ts=utc_now_iso(),
            )
        )
        return accepted

    async def _emit_trace(self, record: TraceRecord) -> None:
        try:
            await self._m13.trace(record, timeout_s=self._config.clients.m13.timeout_s)
        except Exception as exc:  # pragma: no cover
            logger.warning("Failed to emit M13 trace step %s: %s", record.step_id, exc)
