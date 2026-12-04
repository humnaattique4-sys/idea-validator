"""Controlled internet fetch service with allow-list, budget, rate limit, robots, cache, retries, and sanitiser."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

from services.tools.src.config import ToolsConfig
from services.tools.src.repositories import ToolsStoreProtocol
from services.tools.src.services.sanitizer import sanitize_text

logger = logging.getLogger(__name__)


class FetchError(Exception):
    """HTTP-mapped error from M5 Tool Layer."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


@dataclass
class MetricsCounters:
    """In-process Prometheus counters for M5."""

    cache_hits: int = 0
    cache_misses: int = 0
    rate_limited: int = 0
    robots_denied: int = 0
    budget_refused: int = 0
    allowlist_denied: int = 0
    sanitiser_stripped: int = 0


class FetchService:
    """Single controlled exit to the internet."""

    def __init__(
        self,
        config: ToolsConfig,
        store: ToolsStoreProtocol,
        *,
        http_transport: httpx.AsyncBaseTransport | None = None,
        m13_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._cfg = config
        self._store = store
        self._http_transport = http_transport
        self._m13_transport = m13_transport
        self.metrics = MetricsCounters()

    @property
    def user_agent(self) -> str:
        return f"idea-validator-student-project/0.1 (contact: {self._cfg.contact_email})"

    async def fetch(
        self,
        *,
        url: str,
        run_id: str,
        purpose: str,
        method: str = "GET",
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        auth_source: str | None = None,
    ) -> dict[str, Any]:
        parsed = urlparse(url)
        domain = (parsed.hostname or "").lower()
        if parsed.scheme not in {"http", "https"} or not domain:
            raise FetchError(400, "Invalid HTTP/HTTPS URL")

        if domain not in self._cfg.allowlist:
            self.metrics.allowlist_denied += 1
            raise FetchError(403, f"Domain '{domain}' is not in the M5 allow-list")

        await self._check_budget(run_id)

        cache_key = self._cache_key(method, url, params, json_body)
        cached_raw = self._store.get(cache_key)
        if cached_raw is not None:
            self.metrics.cache_hits += 1
            cached = json.loads(cached_raw)
            cached["cache_hit"] = True
            return dict(cached)
        self.metrics.cache_misses += 1

        await self._check_robots(parsed.scheme, domain, url)

        rl = self._cfg.rate_for_domain(domain)
        if not self._store.consume_token(domain, rl.rate_per_sec, rl.burst):
            self.metrics.rate_limited += 1
            raise FetchError(429, f"Per-domain rate limit exceeded for '{domain}'")

        headers = self._build_headers(auth_source)
        response = await self._execute_with_retries(
            method=method.upper(),
            url=url,
            params=params,
            json_body=json_body,
            headers=headers,
        )

        sanitized = sanitize_text(response.text)
        if sanitized.stripped_count > 0:
            self.metrics.sanitiser_stripped += sanitized.stripped_count

        parsed_json: Any = None
        if "application/json" in response.headers.get("content-type", "").lower():
            try:
                parsed_json = json.loads(sanitized.text)
            except json.JSONDecodeError:
                parsed_json = None

        result: dict[str, Any] = {
            "url": url,
            "run_id": run_id,
            "purpose": purpose,
            "status_code": response.status_code,
            "cache_hit": False,
            "sanitized_text": sanitized.text,
            "json_data": parsed_json,
            "injection_stripped": sanitized.stripped_count > 0,
            "stripped_count": sanitized.stripped_count,
            "injection_flags": sanitized.flags,
        }
        self._store.setex(cache_key, self._cfg.response_ttl_seconds, json.dumps(result))
        return result

    async def _check_budget(self, run_id: str) -> None:
        if not self._cfg.m13_url:
            return
        try:
            async with httpx.AsyncClient(
                base_url=self._cfg.m13_url.rstrip("/"),
                timeout=2.0,
                transport=self._m13_transport,
            ) as client:
                resp = await client.get(f"/budget/{run_id}")
                if resp.status_code == 200:
                    data = resp.json()
                    spent_pages = int(data.get("spent", {}).get("pages", 0))
                    cap_pages = int(data.get("cap", {}).get("max_pages", 30))
                    if data.get("over_budget") or spent_pages >= cap_pages:
                        self.metrics.budget_refused += 1
                        raise FetchError(
                            429,
                            f"Per-run page budget exceeded for run_id='{run_id}' "
                            f"({spent_pages}/{cap_pages} pages)",
                        )
        except FetchError:
            raise
        except (httpx.HTTPError, TimeoutError, ValueError) as exc:
            logger.warning("M13 budget check skipped for %s: %s", run_id, exc)

    async def _check_robots(self, scheme: str, domain: str, target_url: str) -> None:
        robots_key = f"tools:robots:{domain}"
        robots_txt = self._store.get(robots_key)
        if robots_txt is None:
            robots_url = f"{scheme}://{domain}/robots.txt"
            try:
                async with httpx.AsyncClient(
                    timeout=3.0, transport=self._http_transport
                ) as client:
                    resp = await client.get(
                        robots_url, headers={"User-Agent": self.user_agent}
                    )
                    robots_txt = resp.text if resp.status_code == 200 else ""
            except (httpx.HTTPError, TimeoutError):
                robots_txt = ""
            self._store.setex(robots_key, self._cfg.robots_ttl_seconds, robots_txt)

        if not robots_txt.strip():
            return
        parser = RobotFileParser()
        parser.parse(robots_txt.splitlines())
        if not parser.can_fetch(self.user_agent, target_url):
            self.metrics.robots_denied += 1
            raise FetchError(403, f"Blocked by robots.txt on '{domain}'")

    async def _execute_with_retries(
        self,
        *,
        method: str,
        url: str,
        params: dict[str, Any] | None,
        json_body: dict[str, Any] | None,
        headers: dict[str, str],
    ) -> httpx.Response:
        last_exc: Exception | None = None
        for attempt in range(self._cfg.max_retries + 1):
            try:
                async with httpx.AsyncClient(
                    timeout=15.0, transport=self._http_transport
                ) as client:
                    resp = await client.request(
                        method,
                        url,
                        params=params,
                        json=json_body,
                        headers=headers,
                    )
                    if resp.status_code in {429, 500, 502, 503, 504} and attempt < self._cfg.max_retries:
                        await asyncio.sleep(self._cfg.base_delay_seconds * (2**attempt))
                        continue
                    resp.raise_for_status()
                    return resp
            except httpx.HTTPStatusError as exc:
                raise FetchError(exc.response.status_code, f"Upstream error: {exc}") from exc
            except (httpx.HTTPError, TimeoutError) as exc:
                last_exc = exc
                if attempt < self._cfg.max_retries:
                    await asyncio.sleep(self._cfg.base_delay_seconds * (2**attempt))
        raise FetchError(502, f"Upstream fetch failed after retries: {last_exc}")

    def _build_headers(self, auth_source: str | None) -> dict[str, str]:
        headers = {
            "User-Agent": self.user_agent,
            "Accept": "application/json, text/plain, text/html",
        }
        if auth_source == "github" and self._cfg.github_token:
            headers["Authorization"] = f"Bearer {self._cfg.github_token}"
            headers["X-GitHub-Api-Version"] = "2022-11-28"
        elif auth_source == "producthunt" and self._cfg.producthunt_token:
            headers["Authorization"] = f"Bearer {self._cfg.producthunt_token}"
        return headers

    @staticmethod
    def _cache_key(
        method: str,
        url: str,
        params: dict[str, Any] | None,
        json_body: dict[str, Any] | None,
    ) -> str:
        payload = json.dumps(
            {"m": method.upper(), "u": url, "p": params or {}, "b": json_body or {}},
            sort_keys=True,
        )
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]
        return f"tools:resp:{digest}"
