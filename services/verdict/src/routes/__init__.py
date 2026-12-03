"""Route definitions for M11 Verdict Engine."""

from services.verdict.src.routes.health import router as health_router
from services.verdict.src.routes.verdict import router as verdict_router

__all__ = ["health_router", "verdict_router"]
