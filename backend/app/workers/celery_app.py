"""Celery application configured with Redis broker/backend and dedicated queues."""

from __future__ import annotations

from celery import Celery

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "aegis_graph_auditor",
    broker=settings.redis_broker_url,
    backend=settings.redis_result_url,
    include=[
        "app.workers.tasks.ingestion_tasks",
        "app.workers.tasks.report_tasks",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_default_queue="default",
    task_routes={
        "aegis.ingestion.*": {"queue": "ingestion"},
        "aegis.auditing.*": {"queue": "auditing"},
        "aegis.reports.*": {"queue": "reports"},
    },
    broker_connection_retry_on_startup=True,
)
