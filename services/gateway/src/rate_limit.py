"""Redis-backed per-client rate limiter for M1 API Gateway."""

from __future__ import annotations

import logging
import time

import redis

logger = logging.getLogger(__name__)


class RateLimiter:
    """Fixed-window 60-second rate limiter backed by Redis (with in-memory fallback)."""

    def __init__(self, redis_url: str, *, limit_per_min: int = 120) -> None:
        self._limit = limit_per_min
        self._redis: redis.Redis | None = (
            redis.Redis.from_url(redis_url, decode_responses=True) if redis_url else None
        )
        self._local_counts: dict[str, tuple[int, int]] = {}

    def ping(self) -> bool:
        if self._redis is None:
            return False
        try:
            return bool(self._redis.ping())
        except redis.RedisError:
            return False

    def allow(self, client_key: str) -> bool:
        """Return True if client_key is within its per-minute quota."""
        bucket = int(time.time() // 60)
        if self._redis is not None:
            key = f"gw:rl:{client_key}:{bucket}"
            try:
                count = int(self._redis.incr(key))  # type: ignore[arg-type]
                if count == 1:
                    self._redis.expire(key, 65)
                return count <= self._limit
            except redis.RedisError as exc:
                logger.warning("Redis rate limiter fallback to memory: %s", exc)

        prev_bucket, prev_count = self._local_counts.get(client_key, (bucket, 0))
        new_count = (prev_count + 1) if prev_bucket == bucket else 1
        self._local_counts[client_key] = (bucket, new_count)
        return new_count <= self._limit
