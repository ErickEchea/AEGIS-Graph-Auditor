"""Document management, versioning, preview, and ingestion job schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import DocumentClassification, PipelineStatus


class DocumentVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID
    version_number: int
    verified_mime_type: str
    file_extension: str
    file_size_bytes: int
    sha256_hash: str
    page_count: int | None
    unreadable_pages_count: int
    ocr_applied: bool
    extraction_model: str | None
    embedding_model: str | None
    embedding_model_version: str | None
    embedding_dim: int | None
    pipeline_version: str
    chunk_count: int
    entity_count: int
    claim_count: int
    status: PipelineStatus
    uploaded_by: uuid.UUID
    created_at: datetime
    updated_at: datetime


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    project_id: uuid.UUID
    original_filename: str
    classification: DocumentClassification
    current_version_id: uuid.UUID | None
    status: PipelineStatus
    uploaded_by: uuid.UUID
    version_number: int = 1
    file_size_bytes: int = 0
    verified_mime_type: str = ""
    page_count: int | None = None
    sha256_hash: str = ""
    created_at: datetime
    updated_at: datetime


class DocumentDetailOut(DocumentOut):
    versions: list[DocumentVersionOut] = []
    latest_job_id: uuid.UUID | None = None
    metadata: dict[str, Any] = {}


class DocumentUploadItemOut(BaseModel):
    document_id: uuid.UUID
    version_id: uuid.UUID
    job_id: uuid.UUID | None
    original_filename: str
    sha256_hash: str
    status: PipelineStatus
    is_duplicate: bool = False
    duplicate_of_document_id: uuid.UUID | None = None


class DocumentUploadBatchResponse(BaseModel):
    uploaded: list[DocumentUploadItemOut]
    total_received: int


class DocumentUpdateRequest(BaseModel):
    classification: DocumentClassification | None = None
    original_filename: str | None = Field(default=None, min_length=1, max_length=240)


class DocumentPreviewPage(BaseModel):
    page_number: int
    text: str
    char_count: int


class DocumentPreviewResponse(BaseModel):
    document_id: uuid.UUID
    version_id: uuid.UUID
    original_filename: str
    verified_mime_type: str
    page_count: int
    pages: list[DocumentPreviewPage]


class IngestionJobEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    stage: str
    status: str
    message: str
    details_json: dict[str, Any]
    created_at: datetime


class IngestionJobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    project_id: uuid.UUID
    document_id: uuid.UUID
    document_version_id: uuid.UUID
    celery_task_id: str | None
    status: PipelineStatus
    current_stage: str
    progress_pct: int
    attempt_count: int
    max_attempts: int
    error_code: str | None
    error_message: str | None
    metrics_json: dict[str, Any]
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime
    events: list[IngestionJobEventOut] = []
