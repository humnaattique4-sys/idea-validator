"""Route exports for M12 Critic and Guardrails."""

from services.critic.src.routes.critic import router as critic_router
from services.critic.src.routes.health import router as health_router

__all__ = ["critic_router", "health_router"]
