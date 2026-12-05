"""FastAPI routes for M6 Knowledge Base."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Response, status
from idea_validator_schemas import (
    CardsListResponse,
    IdeaCard,
    SearchRequest,
    SearchResponse,
)

from services.kb.src.repositories.cache_repository import KBCacheRepository
from services.kb.src.repositories.kb_repository import KBRepository
from services.kb.src.services.search_service import SearchService


def build_kb_router(
    repo: KBRepository,
    cache: KBCacheRepository,
    search_service: SearchService,
) -> APIRouter:
    """Create the M6 Knowledge Base APIRouter."""
    router = APIRouter()

    @router.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "kb"}

    @router.get("/ready")
    def ready() -> dict[str, str]:
        try:
            repo.ping()
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Postgres not ready: {exc}",
            ) from exc
        if not cache.ping():
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Redis not ready",
            )
        return {"status": "ready", "service": "kb", "postgres": "ok", "redis": "ok"}

    @router.get("/metrics")
    def metrics() -> Response:
        return Response(
            content=cache.render_prometheus_metrics(),
            media_type="text/plain; version=0.0.4",
        )

    @router.post("/search", response_model=SearchResponse)
    def search(payload: SearchRequest) -> SearchResponse:
        return search_service.search(payload)

    @router.get("/cards", response_model=CardsListResponse)
    def list_cards(
        source: str | None = Query(default=None),
        niche: str | None = Query(default=None),
        date_from: str | None = Query(default=None),
        date_to: str | None = Query(default=None),
        limit: int = Query(default=50, ge=1, le=500),
        offset: int = Query(default=0, ge=0),
    ) -> CardsListResponse:
        cache.cards_requests_total += 1
        cards, total = repo.list_cards(
            source=source,
            niche=niche,
            date_from=date_from,
            date_to=date_to,
            limit=limit,
            offset=offset,
        )
        return CardsListResponse(cards=cards, total=total, limit=limit, offset=offset)

    @router.get("/cards/{card_id}", response_model=IdeaCard)
    def get_card(card_id: str) -> IdeaCard:
        card = repo.get_card(card_id)
        if card is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Card '{card_id}' not found",
            )
        return card

    @router.get("/stats")
    def stats() -> dict[str, Any]:
        return repo.get_stats()

    return router
