"""Redis and in-memory store for M5 response cache, robots.txt cache, and token-bucket rate limits."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Protocol

import redis


class ToolsStoreProtocol(Protocol):
    """Abstraction over Redis for M5 caching and rate limiting."""

    def ping(self) -> bool: ...
    def get(self, key: str) -> str | None: ...
    def setex(self, key: str, ttl_seconds: int, value: str) -> None: ...
    def consume_token(self, domain: str, rate_per_sec: float, burst: int) -> bool: ...


@dataclass
class InMemoryToolsStore:
    """In-memory store for unit tests."""

    kv: dict[str, tuple[str, float | None]] = field(default_factory=dict)
    buckets: dict[str, tuple[float, float]] = field(default_factory=dict)

    def ping(self) -> bool:
        return True

    def get(self, key: str) -> str | None:
        item = self.kv.get(key)
        if item is None:
            return None
        val, exp = item
        if exp is not None and time.monotonic() > exp:
            self.kv.pop(key, None)
            return None
        return val

    def setex(self, key: str, ttl_seconds: int, value: str) -> None:
        self.kv[key] = (value, time.monotonic() + ttl_seconds)

    def consume_token(self, domain: str, rate_per_sec: float, burst: int) -> bool:
        now = time.monotonic()
        tokens, last_ts = self.buckets.get(domain, (float(burst), now))
        tokens = min(float(burst), tokens + (now - last_ts) * rate_per_sec)
        if tokens < 1.0:
            self.buckets[domain] = (tokens, now)
            return False
        self.buckets[domain] = (tokens - 1.0, now)
        return True


class RedisToolsStore:
    """Redis-backed store for M5 caching and distributed token-bucket rate limiting."""

    def __init__(self, redis_url: str) -> None:
        self._client = redis.Redis.from_url(redis_url, decode_responses=True)

    def ping(self) -> bool:
        return bool(self._client.ping())

    def get(self, key: str) -> str | None:
        val = self._client.get(key)
        return str(val) if val is not None else None

    def setex(self, key: str, ttl_seconds: int, value: str) -> None:
        self._client.setex(key, ttl_seconds, value)

    def consume_token(self, domain: str, rate_per_sec: float, burst: int) -> bool:
        key = f"tools:ratelimit:{domain}"
        now = time.time()
        raw = self._client.get(key)
        if raw is None:
            tokens = float(burst)
            last_ts = now
        else:
            state = json.loads(str(raw))
            tokens = float(state["tokens"])
            last_ts = float(state["ts"])
        tokens = min(float(burst), tokens + (now - last_ts) * rate_per_sec)
        if tokens < 1.0:
            self._client.setex(key, 60, json.dumps({"tokens": tokens, "ts": now}))
            return False
        self._client.setex(key, 60, json.dumps({"tokens": tokens - 1.0, "ts": now}))
        return True
