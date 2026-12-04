"""Core card, profile, and evidence schemas matching Project_Guide.pdf Section 2.1-2.2."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _validate_http_url(value: str) -> str:
    """Validate that a URL uses http or https while preserving exact string formatting."""
    stripped = value.strip()
    if not stripped.startswith(("http://", "https://")):
        raise ValueError("URL must start with 'http://' or 'https://'")
    if len(stripped) <= 8:
        raise ValueError("URL must include a host")
    return stripped


class IdeaCard(BaseModel):
    """Normalized idea card stored in the M6 Knowledge Base (Guide Section 2.1)."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    problem: str
    customer: str
    niche_tags: list[str] = Field(default_factory=list)
    stage: str = Field(default="unknown", min_length=1)
    funding_usd: float | int | None = Field(default=None, ge=0)
    source: str = Field(min_length=1)
    url: str
    published_at: str = Field(min_length=1)
    fetched_at: str = Field(min_length=1)
    text: str = Field(min_length=1)

    @field_validator("url")
    @classmethod
    def check_url(cls, v: str) -> str:
        return _validate_http_url(v)


class StudentProfile(BaseModel):
    """Student constraints and goal stored in M2 (Guide Section 2.1)."""

    model_config = ConfigDict(extra="forbid")

    user_id: str = Field(min_length=1)
    skills: list[str] = Field(default_factory=list)
    hours_per_week: float = Field(gt=0, le=168)
    weeks_available: float = Field(gt=0, le=520)
    team_size: int = Field(ge=1, le=50)
    compute: Literal["laptop", "free_gpu", "paid"]
    goal: Literal["startup", "portfolio", "course_project"]
    interests: list[str] = Field(default_factory=list)


Profile = StudentProfile


class EvidenceItem(BaseModel):
    """Retrieved evidence chunk citing its parent card (Guide Section 2.2)."""

    model_config = ConfigDict(extra="forbid")

    evidence_id: str = Field(min_length=1)
    card_id: str = Field(min_length=1)
    quote: str = Field(min_length=1)
    source: str = Field(min_length=1)
    url: str
    retrieved_at: str = Field(min_length=1)

    @field_validator("url")
    @classmethod
    def check_url(cls, v: str) -> str:
        return _validate_http_url(v)
