"""Client protocols and transport exceptions for M10 Scoring Model service."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from shared.schemas import ScoreRequest


class ClientTimeoutError(TimeoutError):
    """Raised when a model backend or hosted fallback exceeds its timeout."""


class ClientTransportError(RuntimeError):
    """Raised when a model backend or hosted fallback fails."""


@runtime_checkable
class LocalModelClient(Protocol):
    """Interface for the fine-tuned local model (loaded from config.model.resolved_model_path)."""

    async def score(
        self,
        request: ScoreRequest,
        *,
        prompt: str,
        timeout_s: float | None = None,
    ) -> str | dict[str, Any]:
        """Generate a raw JSON string or dict for the given rubric/idea/evidence."""
        ...


@runtime_checkable
class HostedFallbackClient(Protocol):
    """Interface for the hosted fallback model used after local retry exhaustion."""

    async def score(
        self,
        request: ScoreRequest,
        *,
        prompt: str,
        timeout_s: float | None = None,
    ) -> str | dict[str, Any]:
        """Generate a fallback JSON string or dict."""
        ...
