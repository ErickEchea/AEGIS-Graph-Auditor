"""Async Redis client pool for rate limiting, caching, and SSE pub/sub."""

from __future__ import annotations

from redis.asyncio import Redis

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

_redis_client: Redis | None = None


def get_redis_client() -> Redis:
    global _redis_client
    if _redis_client is None:
        settings = get_settings()
        _redis_client = Redis.from_url(
            settings.redis_cache_url,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=5,
            socket_timeout=5,
        )
    return _redis_client


async def close_redis_client() -> None:
    global _redis_client
    if _redis_client is not None:
        await _redis_client.aclose()
        _redis_client = None


async def check_redis_health() -> dict[str, str]:
    try:
        client = get_redis_client()
        ok = await client.ping()
        return {"status": "up" if ok else "down"}
    except Exception as exc:
        logger.warning("redis_health_check_failed", error=str(exc))
        return {"status": "down", "error": type(exc).__name__}
