"""HTTP route exports for M10 Scoring Model service."""

from services.scorer.src.routes.health import router as health_router
from services.scorer.src.routes.scorer import router as scorer_router

__all__ = ["health_router", "scorer_router"]
