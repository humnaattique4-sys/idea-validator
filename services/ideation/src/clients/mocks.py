"""Deterministic mock clients for M6, M7, M12, M13, and ideation model agents."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from prompts.loader import PromptSpec
from shared.schemas import (
    ApprovalCheckRequest,
    ApprovalCheckResponse,
    BudgetConfig,
    ChallengeCheckRequest,
    ChallengeCheckResponse,
    ChallengeObjection,
    ClaimCheckRequest,
    ClaimCheckResponse,
    ClaimCheckResult,
    EvidenceItem,
    IdeaCard,
    NicheGap,
    NicheSummary,
    TraceRecord,
)

ModelReply = str | dict[str, Any] | Exception


def default_fixture_cards() -> list[IdeaCard]:
    """Fixture M6 cards representing existing products and complaint threads."""
    return [
        IdeaCard(
            id="card_existing_1",
            name="FlashDeckPro",
            summary="AI flashcard study generator from PDF lecture slides",
            problem="Exam cramming flashcards",
            customer="Students",
            niche_tags=["edtech", "flashcards"],
            stage="launched",
            source="producthunt",
            url="https://www.producthunt.com/posts/flashdeckpro",
            published_at="2026-09-01",
            fetched_at="2026-11-10",
            text="Generate spaced repetition AI flashcards from uploaded lecture PDF slides.",
        ),
        IdeaCard(
            id="card_csv_1",
            name="ClinicCsvComplaint",
            summary="Manual CSV invoice export fails for small clinics",
            problem="Clinic billing teams lose hours fixing broken CSV invoice exports manually",
            customer="Clinic admins",
            niche_tags=["devtools", "csv-export", "healthcare-ops"],
            stage="unknown",
            source="hackernews",
            url="https://news.ycombinator.com/item?id=4001",
            published_at="2026-10-05",
            fetched_at="2026-11-10",
            text="Manual CSV exports fail and need automated schema validation and audit logs.",
        ),
    ]


def default_fixture_evidence() -> list[EvidenceItem]:
    """Fixture M6 evidence items citing the cards above."""
    return [
        EvidenceItem(
            evidence_id="card_csv_1#c0",
            card_id="card_csv_1",
            quote="Manual CSV exports fail and need automated schema validation and audit logs.",
            source="hackernews",
            url="https://news.ycombinator.com/item?id=4001",
            retrieved_at="2026-11-10T10:00:00Z",
        ),
        EvidenceItem(
            evidence_id="card_existing_1#c0",
            card_id="card_existing_1",
            quote="Generate spaced repetition AI flashcards from uploaded lecture PDF slides.",
            source="producthunt",
            url="https://www.producthunt.com/posts/flashdeckpro",
            retrieved_at="2026-11-10T10:00:00Z",
        ),
    ]


def default_fixture_gaps() -> list[NicheGap]:
    """Fixture M7 niche gaps feeding Ideator."""
    return [
        NicheGap(
            gap_id="gap_csv_export",
            niche_id="niche_csv_export_01",
            niche_name="csv-export",
            title="Underserved demand in clinic CSV invoice validation",
            demand_signal="4 mentions, 3 complaint cards, rising",
            complaint_themes=["manual", "broken", "validation"],
            competitor_count=0,
            card_ids=["card_csv_1"],
        )
    ]


class MockM6Client:
    """Mock M6 Knowledge Base client."""

    def __init__(
        self,
        cards: list[IdeaCard] | None = None,
        evidence: list[EvidenceItem] | None = None,
    ) -> None:
        self._cards = list(cards) if cards is not None else default_fixture_cards()
        self._evidence = (
            list(evidence) if evidence is not None else default_fixture_evidence()
        )
        self.card_calls: list[tuple[str, dict[str, Any] | None]] = []
        self.evidence_calls: list[tuple[str, dict[str, Any] | None]] = []

    async def fetch_cards(
        self,
        query: str = "*",
        filters: dict[str, Any] | None = None,
        *,
        timeout_s: float | None = None,
    ) -> list[IdeaCard]:
        del timeout_s
        self.card_calls.append((query, filters))
        return list(self._cards)

    async def search_evidence(
        self,
        query: str,
        filters: dict[str, Any] | None = None,
        *,
        timeout_s: float | None = None,
    ) -> list[EvidenceItem]:
        del timeout_s
        self.evidence_calls.append((query, filters))
        return list(self._evidence)


class MockM7Client:
    """Mock M7 Niche and Trend Analyst client."""

    def __init__(
        self,
        gaps: list[NicheGap] | None = None,
        niches: list[NicheSummary] | None = None,
    ) -> None:
        self._gaps = list(gaps) if gaps is not None else default_fixture_gaps()
        self._niches = list(niches) if niches is not None else []

    async def get_gaps(self, *, timeout_s: float | None = None) -> list[NicheGap]:
        del timeout_s
        return list(self._gaps)

    async def get_niches(self, *, timeout_s: float | None = None) -> list[NicheSummary]:
        del timeout_s
        return list(self._niches)


class MockM12Client:
    """Mock M12 Critic enforcing ID existence, quote overlap, and budget limits."""

    def __init__(
        self,
        budget: BudgetConfig | None = None,
        min_overlap: float = 0.2,
    ) -> None:
        self._budget = budget or BudgetConfig(
            max_cost_usd=0.50, max_steps=40, max_tokens=40000, max_pages=30
        )
        self._min_overlap = min_overlap
        self.claim_checks: list[ClaimCheckRequest] = []
        self.challenge_reviews: list[ChallengeCheckRequest] = []
        self.approval_checks: list[ApprovalCheckRequest] = []

    async def check_claims(
        self, request: ClaimCheckRequest, *, timeout_s: float | None = None
    ) -> ClaimCheckResponse:
        del timeout_s
        self.claim_checks.append(request)
        by_id = {e.evidence_id: e for e in request.evidence}
        results: list[ClaimCheckResult] = []
        for c in request.claims:
            ids = list(dict.fromkeys(c.evidence_ids))
            if not ids:
                results.append(
                    ClaimCheckResult(
                        claim_id=c.claim_id,
                        claim=c.claim,
                        supported=False,
                        reason="Unsupported: no evidence_ids cited",
                        quote_overlap=0.0,
                    )
                )
                continue
            invented = [eid for eid in ids if eid not in by_id]
            if invented:
                results.append(
                    ClaimCheckResult(
                        claim_id=c.claim_id,
                        claim=c.claim,
                        supported=False,
                        reason=f"Unsupported: invented id(s) {', '.join(invented)}",
                        valid_evidence_ids=[eid for eid in ids if eid in by_id],
                        invented_evidence_ids=invented,
                        quote_overlap=0.0,
                    )
                )
                continue
            claim_toks = set(re.findall(r"[a-z0-9]{3,}", c.claim.lower()))
            quote_toks = set(
                re.findall(r"[a-z0-9]{3,}", " ".join(by_id[eid].quote for eid in ids).lower())
            )
            overlap = round(len(claim_toks & quote_toks) / max(1, len(claim_toks)), 3)
            supported = overlap >= self._min_overlap
            results.append(
                ClaimCheckResult(
                    claim_id=c.claim_id,
                    claim=c.claim,
                    supported=supported,
                    reason=(
                        f"Supported (overlap {overlap:.2f})"
                        if supported
                        else f"Unsupported quote mismatch (overlap {overlap:.2f})"
                    ),
                    valid_evidence_ids=ids,
                    quote_overlap=overlap,
                )
            )
        return ClaimCheckResponse(run_id=request.run_id, results=results)

    async def review_challenges(
        self, request: ChallengeCheckRequest, *, timeout_s: float | None = None
    ) -> ChallengeCheckResponse:
        del timeout_s
        self.challenge_reviews.append(request)
        from shared.schemas import ClaimInput

        claims = [
            ClaimInput(claim_id=f"obj_{i}", claim=o.claim, evidence_ids=o.evidence_ids)
            for i, o in enumerate(request.objections)
        ]
        checked = await self.check_claims(
            ClaimCheckRequest(
                run_id=request.run_id,
                claims=claims,
                evidence=request.evidence,
                use_judge=request.use_judge,
            )
        )
        m11_objs = [
            ChallengeObjection(
                dimension=obj.dimension,
                claim=obj.claim,
                evidence_ids=(res.valid_evidence_ids if res.supported else list(obj.evidence_ids)),
                accepted=res.supported,
            )
            for obj, res in zip(request.objections, checked.results, strict=True)
        ]
        return ChallengeCheckResponse(
            run_id=request.run_id,
            objections=m11_objs,
            results=checked.results,
        )

    async def check_approval(
        self, request: ApprovalCheckRequest, *, timeout_s: float | None = None
    ) -> ApprovalCheckResponse:
        del timeout_s
        self.approval_checks.append(request)
        budget = request.budget or self._budget
        proj_cost = round(request.current_cost_usd + request.estimated_next_cost_usd, 6)
        proj_steps = request.current_steps + request.estimated_next_steps
        proj_tokens = request.current_tokens + request.estimated_next_tokens
        proj_pages = request.current_pages + request.estimated_next_pages
        exceeded: list[str] = []
        if proj_cost > budget.max_cost_usd:
            exceeded.append(f"cost_usd ({proj_cost:.4f} > {budget.max_cost_usd:.4f})")
        if proj_steps > budget.max_steps:
            exceeded.append(f"steps ({proj_steps} > {budget.max_steps})")
        if proj_tokens > budget.max_tokens:
            exceeded.append(f"tokens ({proj_tokens} > {budget.max_tokens})")
        if proj_pages > budget.max_pages:
            exceeded.append(f"pages ({proj_pages} > {budget.max_pages})")
        decision = "require_approval" if exceeded else "allow"
        return ApprovalCheckResponse(
            run_id=request.run_id,
            decision=decision,
            current_cost_usd=request.current_cost_usd,
            estimated_next_cost_usd=request.estimated_next_cost_usd,
            projected_cost_usd=proj_cost,
            budget_limit_cost_usd=budget.max_cost_usd,
            exceeded_limits=exceeded,
            reason=(
                f"Projected cost ${proj_cost:.4f} exceeds cap"
                if exceeded
                else f"Within budget ${proj_cost:.4f}"
            ),
        )


class MockM13Client:
    """In-memory mock M13 trace collector."""

    def __init__(self) -> None:
        self.records: list[TraceRecord] = []

    async def trace(self, record: TraceRecord, *, timeout_s: float | None = None) -> None:
        del timeout_s
        self.records.append(TraceRecord.model_validate(record.model_dump()))


class MockIdeationModelClient:
    """Configurable mock model client for Ideator, Gap Analyst, and Skeptic."""

    def __init__(
        self,
        responses_by_agent: dict[str, list[ModelReply]] | None = None,
        handler: Callable[[PromptSpec, dict[str, Any]], ModelReply] | None = None,
    ) -> None:
        self._responses = {k: list(v) for k, v in (responses_by_agent or {}).items()}
        self._handler = handler
        self.calls: list[dict[str, Any]] = []

    async def generate(
        self,
        prompt: PromptSpec,
        payload: dict[str, Any],
        *,
        timeout_s: float | None = None,
    ) -> str | dict[str, Any]:
        del timeout_s
        self.calls.append(
            {
                "agent": prompt.agent,
                "prompt_version": prompt.version_string,
                "payload": payload,
            }
        )
        if self._handler is not None:
            res = self._handler(prompt, payload)
            if isinstance(res, Exception):
                raise res
            return res

        queue = self._responses.get(prompt.agent)
        if queue:
            res = queue.pop(0)
            if isinstance(res, Exception):
                raise res
            return res

        return _default_agent_reply(prompt, payload)


class MockFallbackModelClient(MockIdeationModelClient):
    """Mock fallback model client invoked when primary model fails retry cap."""


def _default_agent_reply(prompt: PromptSpec, payload: dict[str, Any]) -> dict[str, Any]:
    """Produce realistic schema-valid mock responses referencing provided evidence."""
    evidence_ids: list[str] = list(payload.get("valid_evidence_ids", []))
    first_eid = evidence_ids[0] if evidence_ids else "card_csv_1#c0"

    if prompt.agent == "ideator":
        if payload.get("round_num", 1) > 1:
            return {"ideas": []}
        return {
            "ideas": [
                {
                    "idea_id": "idea_csv_validator",
                    "name": "ClinicCsvGuard",
                    "summary": "Automated CSV schema validator and audit logger for clinic billing",
                    "problem": "Manual CSV exports fail silently during clinic billing runs",
                    "customer": "Small clinic billing teams",
                    "features": ["CSV schema rules", "Row diff preview", "Audit export log"],
                    "niche_tags": ["devtools", "csv-export"],
                    "estimated_hours": 100.0,
                    "evidence_ids": [first_eid],
                }
            ]
        }

    if prompt.agent == "gap_analyst":
        ideas = payload.get("ideas", [])
        return {
            "enrichments": [
                {
                    "idea_id": idea["idea_id"],
                    "complaints": ["Manual CSV exports fail weekly"],
                    "missing_features": ["Automated schema validation", "Audit log export"],
                    "evidence_ids": [first_eid],
                }
                for idea in ideas
            ]
        }

    # Skeptic: defaults to no fatal objections on clean fitting ideas.
    return {"objections": []}
