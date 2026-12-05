"""Unit tests for M1 API Gateway (auth, rate limiting, proxy routing, metrics)."""

from __future__ import annotations

import httpx
from fastapi.testclient import TestClient

from services.gateway.src.config import GatewayConfig
from services.gateway.src.main import create_app
from services.gateway.src.rate_limit import RateLimiter


def _make_mock_client() -> httpx.AsyncClient:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.startswith("/profile/"):
            return httpx.Response(200, json={"user_id": path.split("/")[-1], "goal": "startup"})
        if path == "/validate":
            return httpx.Response(200, json={"run_id": "run_abc123", "status": "completed"})
        if path == "/ideas":
            return httpx.Response(200, json={"ideas": [{"idea_id": "idea_1", "title": "Test"}]})
        if path == "/stats":
            return httpx.Response(200, json={"total_cards": 1804})
        if path == "/health":
            return httpx.Response(200, json={"status": "ok"})
        return httpx.Response(404, json={"detail": "not found"})

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _test_config() -> GatewayConfig:
    return GatewayConfig(
        m2_url="http://profile:8000",
        m3_url="http://orchestrator:8000",
        m6_url="http://kb:8000",
        m7_url="http://analyst:8000",
        m8_url="http://ideation:8000",
        m11_url="http://verdict:8000",
        m12_url="http://critic:8000",
        m13_url="http://agentops:8000",
        redis_url="",
        jwt_secret="test-secret",
        jwt_ttl_seconds=3600,
        rate_limit_per_min=50,
        cors_origins=["http://localhost:3000"],
    )


def test_auth_and_profile_proxy() -> None:
    app = create_app(
        _test_config(),
        limiter=RateLimiter("", limit_per_min=50),
        http_client=_make_mock_client(),
    )
    client = TestClient(app)

    unauth = client.get("/profile")
    assert unauth.status_code == 401

    reg = client.post("/auth/register", json={"email": "student@nu.edu.pk", "password": "secret"})
    assert reg.status_code == 201
    token = reg.json()["access_token"]

    prof = client.get("/profile", headers={"Authorization": f"Bearer {token}"})
    assert prof.status_code == 200
    assert prof.json()["goal"] == "startup"


def test_validate_and_kb_stats_proxy() -> None:
    app = create_app(
        _test_config(),
        limiter=RateLimiter("", limit_per_min=50),
        http_client=_make_mock_client(),
    )
    client = TestClient(app)
    login = client.post("/auth/login", json={"email": "demo@nu.edu.pk", "password": "secret"})
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    val = client.post("/validate", json={"idea_text": "Fast CSV export"}, headers=headers)
    assert val.status_code == 200
    assert val.json()["run_id"] == "run_abc123"

    stats = client.get("/kb/stats", headers=headers)
    assert stats.status_code == 200
    assert stats.json()["total_cards"] == 1804


def test_rate_limiter_returns_429() -> None:
    app = create_app(
        _test_config(),
        limiter=RateLimiter("", limit_per_min=2),
        http_client=_make_mock_client(),
    )
    client = TestClient(app)
    r1 = client.post("/auth/login", json={"email": "a@b.com", "password": "pw12"})
    assert r1.status_code == 200
    r2 = client.post("/auth/login", json={"email": "a@b.com", "password": "pw12"})
    assert r2.status_code == 200
    r3 = client.post("/auth/login", json={"email": "a@b.com", "password": "pw12"})
    assert r3.status_code == 429
