"""Celery ingestion task binding with limited retries on transient failures."""

from __future__ import annotations

from typing import Any

from app.core.exceptions import ServiceUnavailableError
from app.core.logging import get_logger
from app.ingestion.pipeline import run_ingestion_pipeline
from app.workers.celery_app import celery_app

logger = get_logger(__name__)


@celery_app.task(
    name="aegis.ingestion.process_document_version",
    bind=True,
    max_retries=2,
    default_retry_delay=10,
    acks_late=True,
)
def process_document_version(self, job_id: str) -> dict[str, Any]:
    logger.info("celery_ingestion_task_started", job_id=job_id, task_id=self.request.id)
    try:
        return run_ingestion_pipeline(job_id)
    except (ServiceUnavailableError, ConnectionError, TimeoutError) as exc:
        logger.warning(
            "celery_ingestion_transient_error",
            job_id=job_id,
            attempt=self.request.retries + 1,
            error=str(exc),
        )
        raise self.retry(exc=exc, countdown=10 * (2**self.request.retries)) from exc
