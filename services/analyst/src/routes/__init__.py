"""Route exports for M7 Niche and Trend Analyst."""

from services.analyst.src.routes.analyst import router as analyst_router
from services.analyst.src.routes.health import router as health_router

__all__ = ["analyst_router", "health_router"]
