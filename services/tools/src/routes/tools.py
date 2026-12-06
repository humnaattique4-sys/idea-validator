"""HTTP route for M5 POST /fetch."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from services.tools.src.routes.health import get_fetch_service
from services.tools.src.services import FetchError, FetchService

router = APIRouter(tags=["tools"])


class FetchRequest(BaseModel):
    """Input payload for M5 POST /fetch."""

    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=1)
    run_id: str = Field(default="manual", min_length=1)
    purpose: str = Field(default="scout", min_length=1)
    method: str = Field(default="GET")
    params: dict[str, Any] | None = None
    json_body: dict[str, Any] | None = None
    auth_source: str | None = None


@router.post("/fetch")
async def fetch_url(
    payload: FetchRequest,
    service: Annotated[FetchService, Depends(get_fetch_service)],
) -> dict[str, Any]:
    """Fetch an allow-listed URL with rate limiting, robots.txt, caching, budget, and sanitiser."""
    try:
        return await service.fetch(
            url=payload.url,
            run_id=payload.run_id,
            purpose=payload.purpose,
            method=payload.method,
            params=payload.params,
            json_body=payload.json_body,
            auth_source=payload.auth_source,
        )
    except FetchError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
