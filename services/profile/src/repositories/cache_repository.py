"""Redis cache repository with profile_version and rubric_version in every key."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Protocol

import redis


class CacheProtocol(Protocol):
    """Protocol for verdict and retrieval caching."""

    def ping(self) -> bool: ...
    def get_json(self, key: str) -> dict[str, Any] | None: ...
    def set_json(self, key: str, value: dict[str, Any], ttl_seconds: int) -> None: ...
    @property
    def hits(self) -> int: ...
    @property
    def misses(self) -> int: ...


def verdict_cache_key(
    idea_id: str,
    version: int,
    profile_version: int,
    rubric_version: str,
) -> str:
    """Build deterministic verdict cache key including profile_version and rubric_version."""
    return f"verdict:{idea_id}:v{version}:pv{profile_version}:rv{rubric_version}"


def retrieval_cache_key(
    query: str,
    filters: dict[str, Any] | None,
    profile_version: int,
    rubric_version: str,
) -> str:
    """Build deterministic retrieval cache key including profile_version and rubric_version."""
    payload = json.dumps({"q": query, "f": filters or {}}, sort_keys=True)
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
    return f"retrieval:{digest}:pv{profile_version}:rv{rubric_version}"


@dataclass
class InMemoryCache:
    """In-memory cache implementation for unit tests."""

    store: dict[str, str] = field(default_factory=dict)
    _hits: int = 0
    _misses: int = 0

    @property
    def hits(self) -> int:
        return self._hits

    @property
    def misses(self) -> int:
        return self._misses

    def ping(self) -> bool:
        return True

    def get_json(self, key: str) -> dict[str, Any] | None:
        raw = self.store.get(key)
        if raw is None:
            self._misses += 1
            return None
        self._hits += 1
        data: dict[str, Any] = json.loads(raw)
        return data

    def set_json(self, key: str, value: dict[str, Any], ttl_seconds: int) -> None:
        _ = ttl_seconds
        self.store[key] = json.dumps(value)


class RedisCacheRepository:
    """Redis-backed cache with hit/miss counters."""

    def __init__(self, redis_url: str) -> None:
        self._client = redis.Redis.from_url(redis_url, decode_responses=True)
        self._hits = 0
        self._misses = 0

    @property
    def hits(self) -> int:
        return self._hits

    @property
    def misses(self) -> int:
        return self._misses

    def ping(self) -> bool:
        return bool(self._client.ping())

    def get_json(self, key: str) -> dict[str, Any] | None:
        raw = self._client.get(key)
        if raw is None:
            self._misses += 1
            return None
        self._hits += 1
        data: dict[str, Any] = json.loads(str(raw))
        return data

    def set_json(self, key: str, value: dict[str, Any], ttl_seconds: int) -> None:
        self._client.setex(key, ttl_seconds, json.dumps(value))
