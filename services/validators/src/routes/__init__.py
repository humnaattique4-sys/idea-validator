"""Route exports for M9 Validation Agents."""

from services.validators.src.routes.health import router as health_router
from services.validators.src.routes.validators import router as validators_router

__all__ = ["health_router", "validators_router"]
