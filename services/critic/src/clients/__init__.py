"""Client interfaces, HTTP implementations, and mocks for M12 Critic."""

from services.critic.src.clients.http_clients import HttpCriticJudgeClient, HttpM13Client
from services.critic.src.clients.mocks import MockCriticJudgeClient, MockM13Client
from services.critic.src.clients.protocols import (
    CriticClientTimeoutError,
    CriticClientTransportError,
    CriticJudgeClient,
    M13Client,
)

__all__ = [
    "CriticClientTimeoutError",
    "CriticClientTransportError",
    "CriticJudgeClient",
    "HttpCriticJudgeClient",
    "HttpM13Client",
    "M13Client",
    "MockCriticJudgeClient",
    "MockM13Client",
]
