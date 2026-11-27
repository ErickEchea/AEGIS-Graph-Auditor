"""SSE live ingestion progress streaming and controlled job cancellation endpoints."""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncGenerator

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.dependencies.auth import get_current_user
from app.core.database import get_db
from app.core.exceptions import ConflictError
from app.integrations.redis_client import get_redis_client
from app.models.enums import PipelineStatus, UserRole
from app.models.identity import User
from app.schemas.documents import IngestionJobOut
from app.services.document_service import DocumentService
from app.services.workspace_service import WorkspaceService
from app.workers.celery_app import celery_app
from app.workers.events import job_channel_name

router = APIRouter(prefix="/ingestion", tags=["Ingestion"])

_TERMINAL_STATES = {
    PipelineStatus.COMPLETED.value,
    PipelineStatus.PARTIAL.value,
    PipelineStatus.FAILED.value,
    PipelineStatus.CANCELLED.value,
}


@router.get("/{job_id}/stream")
async def stream_ingestion_progress(
    job_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    service = DocumentService(db)
    job = await service.get_ingestion_job(job_id=job_id, user=user)

    initial_payload = {
        "job_id": str(job.id),
        "status": job.status.value,
        "stage": job.current_stage,
        "progress_pct": job.progress_pct,
        "message": job.events[-1].message if job.events else f"Job is {job.status.value}.",
        "metrics": job.metrics_json,
    }

    async def event_generator() -> AsyncGenerator[str, None]:
        yield f"event: progress\ndata: {json.dumps(initial_payload, ensure_ascii=False)}\n\n"
        if job.status.value in _TERMINAL_STATES:
            return

        redis = get_redis_client()
        pubsub = redis.pubsub()
        channel = job_channel_name(job_id)
        await pubsub.subscribe(channel)
        try:
            deadline = asyncio.get_event_loop().time() + 900.0
            while asyncio.get_event_loop().time() < deadline:
                msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=2.0)
                if msg and msg.get("type") == "message":
                    raw = msg.get("data")
                    yield f"event: progress\ndata: {raw}\n\n"
                    try:
                        parsed = json.loads(raw)
                        if parsed.get("status") in _TERMINAL_STATES:
                            return
                    except Exception:
                        pass
                else:
                    yield ": heartbeat\n\n"
        finally:
            await pubsub.unsubscribe(channel)
            await pubsub.aclose()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/{job_id}/cancel", response_model=IngestionJobOut)
async def cancel_ingestion_job(
    job_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> IngestionJobOut:
    service = DocumentService(db)
    job = await service.get_ingestion_job(job_id=job_id, user=user)
    await WorkspaceService(db).assert_access(
        workspace_id=job.workspace_id, user=user, min_role=UserRole.ANALYST
    )
    if job.status.value in _TERMINAL_STATES:
        raise ConflictError(f"Cannot cancel job in terminal state '{job.status.value}'.")

    job.status = PipelineStatus.CANCELLED
    job.current_stage = "CANCELLED"
    await db.flush()
    if job.celery_task_id:
        celery_app.control.revoke(job.celery_task_id, terminate=False)
    return IngestionJobOut.model_validate(job)
