"""Route exports for M8 Idea Generator."""

from services.ideation.src.routes.health import router as health_router
from services.ideation.src.routes.ideation import router as ideation_router

__all__ = ["health_router", "ideation_router"]
