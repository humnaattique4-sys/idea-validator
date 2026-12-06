"""HTTP and SSE proxy routes for M1 API Gateway."""

import hashlib
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from services.gateway.src.auth import create_jwt, decode_jwt, hash_password, verify_password
from services.gateway.src.config import GatewayConfig
from services.gateway.src.rate_limit import RateLimiter


class AuthCredentials(BaseModel):
    """Login/register request payload."""

    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3)
    password: str = Field(min_length=4)


class GatewayMetrics:
    """In-memory Prometheus counters for M1 Gateway."""

    def __init__(self) -> None:
        self.requests_total = 0
        self.rate_limited_total = 0
        self.upstream_errors_total = 0

    def render(self) -> str:
        lines = [
            "# HELP gateway_requests_total Total HTTP requests handled by M1 Gateway",
            "# TYPE gateway_requests_total counter",
            f"gateway_requests_total {self.requests_total}",
            "# HELP gateway_rate_limited_total Total requests rejected with 429",
            "# TYPE gateway_rate_limited_total counter",
            f"gateway_rate_limited_total {self.rate_limited_total}",
            "# HELP gateway_upstream_errors_total Total upstream proxy errors",
            "# TYPE gateway_upstream_errors_total counter",
            f"gateway_upstream_errors_total {self.upstream_errors_total}",
        ]
        return "\n".join(lines) + "\n"


def _make_user_id(email: str) -> str:
    digest = hashlib.sha256(email.strip().lower().encode()).hexdigest()[:10]
    return f"u_{digest}"


def build_gateway_router(
    config: GatewayConfig,
    limiter: RateLimiter,
    metrics: GatewayMetrics,
    http_client: httpx.AsyncClient,
) -> APIRouter:
    """Build all M1 API Gateway routes."""
    router = APIRouter()
    users_by_email: dict[str, tuple[str, str]] = {}

    def _enforce_rate_limit(request: Request) -> None:
        metrics.requests_total += 1
        host = request.client.host if request.client else "unknown"
        if not limiter.allow(host):
            metrics.rate_limited_total += 1
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded",
            )

    def _require_user(
        request: Request,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        _enforce_rate_limit(request)
        if not authorization or not authorization.lower().startswith("bearer "):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing Bearer token",
            )
        token = authorization.split(" ", 1)[1].strip()
        claims = decode_jwt(token, secret=config.jwt_secret)
        if claims is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired token",
            )
        return claims

    async def _proxy_json(
        method: str,
        url: str,
        *,
        json_body: Any = None,
        params: dict[str, Any] | None = None,
    ) -> Response:
        try:
            resp = await http_client.request(method, url, json=json_body, params=params)
        except httpx.HTTPError as exc:
            metrics.upstream_errors_total += 1
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Upstream error contacting {url}: {exc}",
            ) from exc
        return Response(
            content=resp.content,
            status_code=resp.status_code,
            media_type=resp.headers.get("content-type", "application/json"),
        )

    @router.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "gateway"}

    @router.get("/ready")
    async def ready() -> dict[str, Any]:
        checks: dict[str, str] = {}
        for name, base in (("m2", config.m2_url), ("m3", config.m3_url), ("m6", config.m6_url)):
            try:
                r = await http_client.get(f"{base}/health", timeout=2.0)
                checks[name] = "ok" if r.status_code == 200 else f"http_{r.status_code}"
            except httpx.HTTPError:
                checks[name] = "unreachable"
        return {"status": "ready", "service": "gateway", "upstreams": checks}

    @router.get("/metrics")
    def get_metrics() -> Response:
        return Response(content=metrics.render(), media_type="text/plain; version=0.0.4")

    @router.post("/auth/register", status_code=status.HTTP_201_CREATED)
    def register(payload: AuthCredentials, request: Request) -> dict[str, str]:
        _enforce_rate_limit(request)
        email_norm = payload.email.strip().lower()
        if email_norm in users_by_email:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="User already registered"
            )
        uid = _make_user_id(email_norm)
        users_by_email[email_norm] = (uid, hash_password(payload.password))
        token = create_jwt(
            user_id=uid,
            email=email_norm,
            secret=config.jwt_secret,
            ttl_seconds=config.jwt_ttl_seconds,
        )
        return {"user_id": uid, "email": email_norm, "access_token": token, "token_type": "bearer"}

    @router.post("/auth/login")
    def login(payload: AuthCredentials, request: Request) -> dict[str, str]:
        _enforce_rate_limit(request)
        email_norm = payload.email.strip().lower()
        rec = users_by_email.get(email_norm)
        if rec is None:
            # Auto-provision dev user on first login for seamless local demo
            uid = _make_user_id(email_norm)
            users_by_email[email_norm] = (uid, hash_password(payload.password))
        else:
            uid, pw_hash = rec
            if not verify_password(payload.password, pw_hash):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials"
                )
        token = create_jwt(
            user_id=uid,
            email=email_norm,
            secret=config.jwt_secret,
            ttl_seconds=config.jwt_ttl_seconds,
        )
        return {"user_id": uid, "email": email_norm, "access_token": token, "token_type": "bearer"}

    @router.get("/profile")
    async def get_profile(user: Annotated[dict[str, Any], Depends(_require_user)]) -> Response:
        return await _proxy_json("GET", f"{config.m2_url}/profile/{user['sub']}")

    @router.put("/profile")
    async def put_profile(
        payload: dict[str, Any], user: Annotated[dict[str, Any], Depends(_require_user)]
    ) -> Response:
        payload["user_id"] = user["sub"]
        return await _proxy_json("PUT", f"{config.m2_url}/profile/{user['sub']}", json_body=payload)

    @router.post("/discover")
    async def discover(
        payload: dict[str, Any], user: Annotated[dict[str, Any], Depends(_require_user)]
    ) -> Response:
        # Route to M8 Ideation /generate if available, else M3 /discover
        if config.m8_url:
            # M8 GenerateRequest forbids extra fields; the profile carries user_id.
            return await _proxy_json("POST", f"{config.m8_url}/generate", json_body=payload)
        payload.setdefault("user_id", user["sub"])
        return await _proxy_json("POST", f"{config.m3_url}/discover", json_body=payload)

    @router.post("/validate")
    async def validate(
        payload: dict[str, Any], user: Annotated[dict[str, Any], Depends(_require_user)]
    ) -> Response:
        if "idea" in payload and "profile" in payload:
            m3_payload = payload
        else:
            title = str(payload.get("idea_title") or payload.get("title") or "Untitled Idea")
            text = str(payload.get("idea_text") or payload.get("text") or title)
            profile = payload.get("profile")
            if not isinstance(profile, dict):
                try:
                    prof_resp = await http_client.get(f"{config.m2_url}/profile/{user['sub']}")
                    if prof_resp.status_code == 200:
                        profile = prof_resp.json()
                except httpx.HTTPError:
                    profile = None
            if not isinstance(profile, dict):
                profile = {
                    "user_id": user["sub"],
                    "skills": ["python"],
                    "hours_per_week": 15,
                    "weeks_available": 12,
                    "team_size": 1,
                    "compute": "laptop",
                    "goal": "portfolio",
                    "interests": ["devtools"],
                }
            interests_list = [str(x) for x in (profile.get("interests") or [])]
            clean_profile: dict[str, Any] = {
                "user_id": str(profile.get("user_id") or user["sub"]),
                "skills": [str(x) for x in (profile.get("skills") or [])],
                "hours_per_week": float(profile.get("hours_per_week") or 15),
                "weeks_available": float(profile.get("weeks_available") or 12),
                "team_size": int(profile.get("team_size") or 1),
                "compute": profile.get("compute") or "laptop",
                "goal": profile.get("goal") or "portfolio",
                "interests": interests_list,
            }
            slug = hashlib.sha256(f"{title}:{text}".encode()).hexdigest()[:8]
            today = datetime.now(UTC).date().isoformat()
            m3_payload = {
                "idea": {
                    "id": f"idea_{slug}",
                    "name": title,
                    "summary": text[:200],
                    "problem": text,
                    "customer": "Target software users",
                    "niche_tags": interests_list[:3] or ["software"],
                    "stage": "unknown",
                    "funding_usd": None,
                    "source": "own",
                    "url": f"https://idea-validator.local/ideas/idea_{slug}",
                    "published_at": today,
                    "fetched_at": today,
                    "text": text,
                },
                "profile": clean_profile,
                "skip_clarifying_questions": bool(payload.get("skip_clarifying_questions", False)),
            }
            if payload.get("m6_query"):
                m3_payload["m6_query"] = payload["m6_query"]
        return await _proxy_json("POST", f"{config.m3_url}/validate", json_body=m3_payload)

    @router.get("/runs/{run_id}")
    async def get_run(
        run_id: str, user: Annotated[dict[str, Any], Depends(_require_user)]
    ) -> Response:
        return await _proxy_json("GET", f"{config.m3_url}/runs/{run_id}")

    @router.get("/runs/{run_id}/events")
    async def stream_run_events(
        run_id: str,
        request: Request,
        follow: bool = Query(default=False),
        token: str | None = Query(default=None),
        authorization: str | None = Header(default=None),
    ) -> StreamingResponse:
        # EventSource in browsers cannot set custom Authorization headers; accept ?token= too
        auth_header = authorization or (f"Bearer {token}" if token else None)
        _require_user(request, auth_header)

        async def _sse_proxy() -> AsyncIterator[bytes]:
            url = f"{config.m3_url}/runs/{run_id}/events"
            async with http_client.stream(
                "GET", url, params={"follow": str(follow).lower()}, timeout=None
            ) as upstream:
                async for chunk in upstream.aiter_bytes():
                    yield chunk

        return StreamingResponse(_sse_proxy(), media_type="text/event-stream")

    @router.post("/runs/{run_id}/answer")
    async def answer_run(
        run_id: str,
        payload: dict[str, Any],
        user: Annotated[dict[str, Any], Depends(_require_user)],
    ) -> Response:
        return await _proxy_json("POST", f"{config.m3_url}/runs/{run_id}/answer", json_body=payload)

    @router.post("/runs/{run_id}/approve")
    async def approve_run(
        run_id: str,
        payload: dict[str, Any],
        user: Annotated[dict[str, Any], Depends(_require_user)],
    ) -> Response:
        return await _proxy_json(
            "POST", f"{config.m3_url}/runs/{run_id}/approve", json_body=payload
        )

    @router.post("/runs/{run_id}/challenge")
    async def challenge_run(
        run_id: str,
        payload: dict[str, Any],
        user: Annotated[dict[str, Any], Depends(_require_user)],
    ) -> Response:
        objections = payload.get("objections")
        if isinstance(objections, list):
            for obj in objections:
                if isinstance(obj, dict) and "dimension" not in obj:
                    obj["dimension"] = "competition"
        return await _proxy_json(
            "POST", f"{config.m3_url}/runs/{run_id}/challenge", json_body=payload
        )

    @router.post("/runs/{run_id}/whatif")
    async def whatif_run(
        run_id: str,
        payload: dict[str, Any],
        user: Annotated[dict[str, Any], Depends(_require_user)],
    ) -> Response:
        if not payload:
            payload = {"apply_best_change": True}
        return await _proxy_json("POST", f"{config.m3_url}/runs/{run_id}/whatif", json_body=payload)

    @router.get("/ideas")
    async def list_ideas(user: Annotated[dict[str, Any], Depends(_require_user)]) -> Response:
        return await _proxy_json("GET", f"{config.m2_url}/ideas", params={"user_id": user["sub"]})

    @router.get("/ideas/{idea_id}/versions")
    async def list_idea_versions(
        idea_id: str, user: Annotated[dict[str, Any], Depends(_require_user)]
    ) -> Response:
        return await _proxy_json("GET", f"{config.m2_url}/ideas/{idea_id}/versions")

    @router.get("/compare")
    async def compare_ideas(
        user: Annotated[dict[str, Any], Depends(_require_user)],
        left: str = Query(...),
        right: str = Query(...),
    ) -> Response:
        return await _proxy_json(
            "GET", f"{config.m2_url}/compare", params={"left": left, "right": right}
        )

    @router.post("/kb/search")
    async def kb_search(
        payload: dict[str, Any], user: Annotated[dict[str, Any], Depends(_require_user)]
    ) -> Response:
        return await _proxy_json("POST", f"{config.m6_url}/search", json_body=payload)

    @router.get("/kb/cards")
    async def kb_cards(
        user: Annotated[dict[str, Any], Depends(_require_user)],
        source: str | None = Query(default=None),
        niche: str | None = Query(default=None),
        limit: int = Query(default=20, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
    ) -> Response:
        params: dict[str, Any] = {"limit": limit, "offset": offset}
        if source:
            params["source"] = source
        if niche:
            params["niche"] = niche
        return await _proxy_json("GET", f"{config.m6_url}/cards", params=params)

    @router.get("/kb/stats")
    async def kb_stats(user: Annotated[dict[str, Any], Depends(_require_user)]) -> Response:
        return await _proxy_json("GET", f"{config.m6_url}/stats")

    @router.get("/agentops/metrics")
    async def agentops_metrics(user: Annotated[dict[str, Any], Depends(_require_user)]) -> Response:
        return await _proxy_json("GET", f"{config.m13_url}/metrics")

    @router.get("/agentops/registry")
    async def agentops_registry(
        user: Annotated[dict[str, Any], Depends(_require_user)],
    ) -> Response:
        return await _proxy_json("GET", f"{config.m13_url}/registry")

    @router.get("/agentops/runs/{run_id}/trace")
    async def agentops_trace(
        run_id: str, user: Annotated[dict[str, Any], Depends(_require_user)]
    ) -> Response:
        return await _proxy_json("GET", f"{config.m13_url}/runs/{run_id}/trace")

    return router
