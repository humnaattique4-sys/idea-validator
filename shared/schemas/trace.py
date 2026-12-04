"""Observability trace record schema matching Project_Guide.pdf Section 2.3."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class TraceRecord(BaseModel):
    """Execution trace entry written to M13 for every agent, tool, or decision step."""

    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(min_length=1)
    step_id: int = Field(ge=0)
    parent_step: int | None = Field(default=None, ge=0)
    agent: str = Field(min_length=1)
    kind: Literal["tool_call", "llm_call", "decision"]
    tool: str | None = None
    input: Any = None
    output: Any = None
    tokens_in: int = Field(default=0, ge=0)
    tokens_out: int = Field(default=0, ge=0)
    cost_usd: float = Field(default=0.0, ge=0.0)
    latency_ms: float = Field(default=0.0, ge=0.0)
    retries: int = Field(default=0, ge=0)
    model: str | None = None
    prompt_version: str | None = None
    cache_hit: bool = False
    fallback: bool = False
    error: str | None = None
    ts: str = Field(min_length=1)
