"""Redis search cache and Prometheus metrics counters for M6 Knowledge Base."""

from __future__ import annotations

import hashlib
import json
import logging
from typing import Any

import redis

logger = logging.getLogger(__name__)


class KBCacheRepository:
    """Caches POST /search responses in Redis and tracks KB Prometheus metrics."""

    def __init__(self, redis_url: str, *, ttl_seconds: int = 600) -> None:
        self._ttl = ttl_seconds
        self._client: redis.Redis[Any] | None = None
        if redis_url:
            self._client = redis.Redis.from_url(redis_url, decode_responses=True)

        self.search_requests_total = 0
        self.search_cache_hits_total = 0
        self.search_cache_misses_total = 0
        self.cards_requests_total = 0
        self.search_latency_ms_sum = 0.0
        self.search_latency_count = 0

    def ping(self) -> bool:
        if self._client is None:
            return False
        return bool(self._client.ping())

    @staticmethod
    def build_search_key(query: str, filters: dict[str, Any], top_k: int) -> str:
        payload = json.dumps(
            {"query": query.strip().lower(), "filters": filters, "top_k": top_k},
            sort_keys=True,
        )
        digest = hashlib.sha256(payload.encode()).hexdigest()[:24]
        return f"kb:search:{digest}"

    def get_cached_search(self, key: str) -> dict[str, Any] | None:
        if self._client is None:
            return None
        try:
            raw = self._client.get(key)
            if not isinstance(raw, str):
                return None
            loaded = json.loads(raw)
            return loaded if isinstance(loaded, dict) else None
        except (redis.RedisError, json.JSONDecodeError) as exc:
            logger.warning("Redis cache read failed: %s", exc)
            return None

    def set_cached_search(self, key: str, payload: dict[str, Any]) -> None:
        if self._client is None:
            return
        try:
            self._client.setex(key, self._ttl, json.dumps(payload))
        except redis.RedisError as exc:
            logger.warning("Redis cache write failed: %s", exc)

    def render_prometheus_metrics(self) -> str:
        lines = [
            "# HELP kb_search_requests_total Total POST /search requests",
            "# TYPE kb_search_requests_total counter",
            f"kb_search_requests_total {self.search_requests_total}",
            "# HELP kb_search_cache_hits_total Total POST /search Redis cache hits",
            "# TYPE kb_search_cache_hits_total counter",
            f"kb_search_cache_hits_total {self.search_cache_hits_total}",
            "# HELP kb_search_cache_misses_total Total POST /search Redis cache misses",
            "# TYPE kb_search_cache_misses_total counter",
            f"kb_search_cache_misses_total {self.search_cache_misses_total}",
            "# HELP kb_cards_requests_total Total GET /cards requests",
            "# TYPE kb_cards_requests_total counter",
            f"kb_cards_requests_total {self.cards_requests_total}",
            "# HELP kb_search_latency_ms_sum Sum of POST /search latency in ms",
            "# TYPE kb_search_latency_ms_sum counter",
            f"kb_search_latency_ms_sum {self.search_latency_ms_sum:.2f}",
            "# HELP kb_search_latency_ms_count Count of POST /search observations",
            "# TYPE kb_search_latency_ms_count counter",
            f"kb_search_latency_ms_count {self.search_latency_count}",
        ]
        return "\n".join(lines) + "\n"
