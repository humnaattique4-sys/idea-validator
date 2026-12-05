"""Parallel M9 validation orchestrator running the 4 scorers via asyncio.gather."""

from __future__ import annotations

import asyncio

from rubrics.loader import RubricLoader, RubricSpec
from services.validators.src.clients import (
    HostedModelClient,
    M6Client,
    M10Client,
    M13Client,
)
from services.validators.src.repositories import ValidatorsConfig
from services.validators.src.services.scorers import (
    BaseScorer,
    CompetitionDiffScorer,
    DemandPainScorer,
    FeasibilityScorer,
    RiskScorer,
    ScorerContext,
    ScorerOutcome,
    StepIdCounter,
)
from shared.schemas import (
    ALL_DIMENSIONS,
    AbstainResult,
    DimensionName,
    DimensionScore,
    ValidateScoresRequest,
    ValidateScoresResponse,
)


class ValidationOrchestrator:
    """Runs Demand/Pain, Competition/Diff, Feasibility/Learning, and Risk in parallel."""

    def __init__(
        self,
        *,
        m6: M6Client,
        m10: M10Client,
        hosted: HostedModelClient,
        m13: M13Client,
        rubrics: dict[DimensionName, RubricSpec],
        config: ValidatorsConfig,
    ) -> None:
        self._m6 = m6
        self._m10 = m10
        self._hosted = hosted
        self._m13 = m13
        self._rubrics = rubrics
        self._config = config

    @classmethod
    def load_rubrics_for_config(
        cls, config: ValidatorsConfig, loader: RubricLoader
    ) -> dict[DimensionName, RubricSpec]:
        """Load every dimension rubric matching pinned versions in validators.yaml."""
        return {
            dim: loader.load(dim, version=config.rubrics.versions[dim])
            for dim in ALL_DIMENSIONS
        }

    async def validate_scores(self, request: ValidateScoresRequest) -> ValidateScoresResponse:
        """Execute all four scorers concurrently and return canonical six-dimension results."""
        counter = StepIdCounter(start=1)
        scorer_classes: tuple[type[BaseScorer], ...] = (
            DemandPainScorer,
            CompetitionDiffScorer,
            FeasibilityScorer,
            RiskScorer,
        )
        scorers = [
            cls(
                m6=self._m6,
                m10=self._m10,
                hosted=self._hosted,
                m13=self._m13,
                rubrics=self._rubrics,
                config=self._config,
                step_counter=counter,
            )
            for cls in scorer_classes
        ]

        context = ScorerContext(
            trend_growth=request.trend_growth,
            trend_matched=request.trend_matched,
            trend_niche=request.trend_niche,
            trend_status=request.trend_status,
        )
        semaphore = asyncio.Semaphore(self._config.execution.max_concurrency)

        async def _guarded(scorer: BaseScorer) -> ScorerOutcome:
            async with semaphore:
                return await scorer.run(
                    request.idea, request.profile, request.run_id, context=context
                )

        if self._config.execution.parallel_scorers:
            outcomes = list(await asyncio.gather(*(_guarded(s) for s in scorers)))
        else:
            outcomes = []
            for scorer in scorers:
                outcomes.append(await _guarded(scorer))

        all_scores: list[DimensionScore] = []
        all_abstains: list[AbstainResult] = []
        all_flags: list[str] = []
        for outcome in outcomes:
            all_scores.extend(outcome.scores)
            all_abstains.extend(outcome.abstains)
            all_flags.extend(outcome.injection_flags)

        order_index = {dim: idx for idx, dim in enumerate(ALL_DIMENSIONS)}
        all_scores.sort(key=lambda item: order_index[item.dimension])
        all_abstains.sort(key=lambda item: order_index[item.dimension])

        return ValidateScoresResponse(
            run_id=request.run_id,
            idea_id=request.idea.id,
            scores=all_scores,
            abstains=all_abstains,
            injection_flags=list(dict.fromkeys(all_flags)),
        )
