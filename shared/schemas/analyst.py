"""M7 Niche and Trend Analyst schemas matching Project_Guide.pdf Section 2."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from shared.schemas.cards import IdeaCard

NicheStatus = Literal["rising", "flat", "saturated"]


class NicheSummary(BaseModel):
    """Named niche cluster summary matching Guide Figure 1 (`niches`)."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    size: int = Field(ge=1)
    trend_slope: float
    status: NicheStatus
    niche_tags: list[str] = Field(default_factory=list)
    card_ids: list[str] = Field(min_length=1)


class NicheStat(BaseModel):
    """Monthly time-series record per niche matching Guide Figure 1 (`niche_stats`)."""

    model_config = ConfigDict(extra="forbid")

    niche_id: str = Field(min_length=1)
    month: str = Field(pattern=r"^\d{4}-\d{2}$")
    launches: int = Field(ge=0)
    mentions: int = Field(ge=0)

    @model_validator(mode="after")
    def validate_mentions_ge_launches(self) -> NicheStat:
        if self.mentions < self.launches:
            raise ValueError(
                f"mentions ({self.mentions}) must be >= launches ({self.launches})"
            )
        return self


class NicheGap(BaseModel):
    """Identified niche opportunity with demand/complaint signals and cited card_ids."""

    model_config = ConfigDict(extra="forbid")

    gap_id: str = Field(min_length=1)
    niche_id: str = Field(min_length=1)
    niche_name: str = Field(min_length=1)
    title: str = Field(min_length=1)
    demand_signal: str = Field(min_length=1)
    complaint_themes: list[str] = Field(default_factory=list)
    competitor_count: int = Field(ge=0)
    card_ids: list[str] = Field(min_length=1)


class AnalyzeRequest(BaseModel):
    """Input payload for M7 POST /analyze."""

    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(default="analyst_run", min_length=1)
    cards: list[IdeaCard] | None = None
    use_m6: bool = False
    m6_query: str = "*"
    m6_filters: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_card_source(self) -> AnalyzeRequest:
        if self.cards is None and not self.use_m6:
            raise ValueError("Either 'cards' must be provided or 'use_m6' must be true")
        return self


class AnalyzeResponse(BaseModel):
    """Output payload for M7 POST /analyze."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    analyzed_at: str = Field(min_length=1)
    card_count: int = Field(ge=0)
    niches: list[NicheSummary] = Field(default_factory=list)
    niche_stats: list[NicheStat] = Field(default_factory=list)
    gaps: list[NicheGap] = Field(default_factory=list)


class NichesListResponse(BaseModel):
    """Output payload for M7 GET /niches."""

    model_config = ConfigDict(extra="forbid")

    last_analyzed_at: str | None = None
    niches: list[NicheSummary] = Field(default_factory=list)


class GapsListResponse(BaseModel):
    """Output payload for M7 GET /gaps."""

    model_config = ConfigDict(extra="forbid")

    last_analyzed_at: str | None = None
    gaps: list[NicheGap] = Field(default_factory=list)


class TrendGrowthRequest(BaseModel):
    """Input payload for M7 POST /trend-growth (consumed by M9/M3)."""

    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(default="analyst_trend", min_length=1)
    idea: IdeaCard | None = None
    niche_id: str | None = None
    niche_tags: list[str] = Field(default_factory=list)
    text: str = ""

    @model_validator(mode="after")
    def validate_query_present(self) -> TrendGrowthRequest:
        if (
            self.idea is None
            and not (self.niche_id or "").strip()
            and not self.niche_tags
            and not self.text.strip()
        ):
            raise ValueError(
                "Provide at least one of 'idea', 'niche_id', 'niche_tags', or 'text'"
            )
        return self


class TrendGrowthResponse(BaseModel):
    """Output payload for M7 POST /trend-growth (trend_growth is null if unmatched)."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    matched: bool
    trend_growth: float | None = None
    niche_id: str | None = None
    niche_name: str | None = None
    status: NicheStatus | None = None
    card_ids: list[str] = Field(default_factory=list)
    reason: str = Field(min_length=1)
