"""FastAPI application entrypoint for M4 Scout Agents (on-demand + probes)."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field

from services.scouts.src.clients import M5ToolsClient
from services.scouts.src.config import ScoutsConfig, get_scouts_config
from services.scouts.src.repositories import RawItemStore
from services.scouts.src.services import run_scouts


class ScoutTriggerRequest(BaseModel):
    """On-demand scout trigger payload for POST /scout."""

    model_config = ConfigDict(extra="forbid")

    source: Literal["hn", "github", "producthunt", "all"] = "all"
    since: str | None = None
    target: int = Field(default=50, ge=1, le=2000)
    run_id: str | None = None


def create_app(
    config: ScoutsConfig | None = None,
    *,
    tools_client: M5ToolsClient | None = None,
    store: RawItemStore | None = None,
) -> FastAPI:
    """Create and configure the M4 Scouts FastAPI application."""
    cfg = config or get_scouts_config()
    tools = tools_client or M5ToolsClient(
        cfg.tools_url,
        timeout_s=cfg.request_timeout_s,
        rate_limit_backoff_s=cfg.rate_limit_backoff_s,
    )
    raw_store = store or RawItemStore(cfg.raw_data_dir, database_url=cfg.database_url)

    application = FastAPI(
        title="M4 Scout Agents",
        description="Official-API scouts (HN, GitHub, Product Hunt) routed exclusively through M5.",
        version="1.0.0",
    )

    @application.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "scouts"}

    @application.get("/ready")
    async def ready() -> dict[str, str]:
        if not await tools.health():
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="M5 Tool Layer is unreachable",
            )
        return {"status": "ready", "service": "scouts", "m5": "ok"}

    @application.post("/scout")
    async def trigger_scout(payload: ScoutTriggerRequest) -> dict[str, Any]:
        run_id = payload.run_id or f"scout_{uuid.uuid4().hex[:8]}"
        return await run_scouts(
            source=payload.source,
            tools=tools,
            store=raw_store,
            run_id=run_id,
            target_per_source=payload.target,
            since=payload.since,
        )

    return application


app = create_app()
