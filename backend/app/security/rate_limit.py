"""Sliding-window rate limiter backed by Redis."""

from __future__ import annotations

import time

from redis.asyncio import Redis

from app.core.exceptions import RateLimitError
from app.core.logging import get_logger

logger = get_logger(__name__)


async def enforce_rate_limit(
    redis: Redis | None,
    *,
    key_prefix: str,
    identifier: str,
    limit: int,
    window_seconds: int = 60,
) -> None:
    if redis is None:
        return

    now = time.time()
    window_start = now - window_seconds
    redis_key = f"aegis:rl:{key_prefix}:{identifier}"
    try:
        pipe = redis.pipeline()
        pipe.zremrangebyscore(redis_key, 0, window_start)
        pipe.zadd(redis_key, {f"{now}:{identifier}": now})
        pipe.zcard(redis_key)
        pipe.expire(redis_key, window_seconds + 5)
        results = await pipe.execute()
        count = int(results[2])
    except Exception as exc:
        logger.warning("rate_limiter_redis_unavailable", error=str(exc))
        return

    if count > limit:
        raise RateLimitError(
            f"Rate limit exceeded ({limit} requests per {window_seconds}s). Please retry later.",
            details={"limit": limit, "window_seconds": window_seconds},
        )
