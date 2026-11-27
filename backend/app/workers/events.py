"""Redis Pub/Sub event broadcaster for live SSE ingestion progress streaming."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Any

import redis as sync_redis

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)


def job_channel_name(job_id: uuid.UUID | str) -> str:
    return f"aegis:job:{job_id}:events"


def publish_job_progress_sync(
    *,
    job_id: uuid.UUID | str,
    status: str,
    stage: str,
    progress_pct: int,
    message: str,
    details: dict[str, Any] | None = None,
) -> None:
    settings = get_settings()
    payload = {
        "job_id": str(job_id),
        "status": status,
        "stage": stage,
        "progress_pct": progress_pct,
        "message": message,
        "details": details or {},
        "timestamp": datetime.now(UTC).isoformat(),
    }
    try:
        client = sync_redis.Redis.from_url(settings.redis_cache_url, decode_responses=True)
        try:
            client.publish(job_channel_name(job_id), json.dumps(payload, ensure_ascii=False))
        finally:
            client.close()
    except Exception as exc:
        logger.warning("redis_pubsub_publish_failed", job_id=str(job_id), error=str(exc))
