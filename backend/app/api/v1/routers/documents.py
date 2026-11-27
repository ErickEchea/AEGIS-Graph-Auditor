"""Document upload, listing, versioning, preview, download, reprocessing, and job status endpoints."""

from __future__ import annotations

import math
import uuid

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.dependencies.auth import get_current_user, rate_limit_api
from app.core.database import get_db
from app.models.documents import Document, DocumentVersion
from app.models.enums import DocumentClassification, PipelineStatus
from app.models.identity import User
from app.schemas.common import MessageResponse, PaginatedResponse
from app.schemas.documents import (
    DocumentDetailOut,
    DocumentOut,
    DocumentPreviewResponse,
    DocumentUpdateRequest,
    DocumentUploadBatchResponse,
    DocumentUploadItemOut,
    DocumentVersionOut,
    IngestionJobOut,
)
from app.services.document_service import DocumentService

router = APIRouter(tags=["Documents"], dependencies=[Depends(rate_limit_api)])


def _map_document_out(doc: Document, version: DocumentVersion | None) -> DocumentOut:
    return DocumentOut(
        id=doc.id,
        workspace_id=doc.workspace_id,
        project_id=doc.project_id,
        original_filename=doc.original_filename,
        classification=doc.classification,
        current_version_id=doc.current_version_id,
        status=doc.status,
        uploaded_by=doc.uploaded_by,
        version_number=version.version_number if version else 1,
        file_size_bytes=version.file_size_bytes if version else 0,
        verified_mime_type=version.verified_mime_type if version else "",
        page_count=version.page_count if version else None,
        sha256_hash=version.sha256_hash if version else "",
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )


@router.post(
    "/projects/{project_id}/documents/upload",
    response_model=DocumentUploadBatchResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def upload_documents(
    project_id: uuid.UUID,
    files: list[UploadFile] = File(...),
    classification: DocumentClassification = Form(default=DocumentClassification.OTHER),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DocumentUploadBatchResponse:
    service = DocumentService(db)
    uploaded = await service.upload_documents(
        project_id=project_id,
        user=user,
        files=files,
        classification=classification,
    )
    return DocumentUploadBatchResponse(uploaded=uploaded, total_received=len(files))


@router.get("/workspaces/{workspace_id}/documents", response_model=PaginatedResponse[DocumentOut])
async def list_workspace_documents(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    search: str | None = Query(default=None, max_length=160),
    doc_status: PipelineStatus | None = Query(default=None, alias="status"),
    classification: DocumentClassification | None = Query(default=None),
    sort_by: str = Query(default="created_at"),
    sort_order: str = Query(default="desc"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[DocumentOut]:
    service = DocumentService(db)
    rows, total = await service.list_documents(
        workspace_id=workspace_id,
        user=user,
        project_id=project_id,
        page=page,
        page_size=page_size,
        search=search,
        status=doc_status,
        classification=classification,
        sort_by=sort_by,
        sort_order=sort_order,
    )
    return PaginatedResponse(
        items=[_map_document_out(doc, ver) for doc, ver in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=max(1, math.ceil(total / page_size)),
    )


@router.get("/documents/{document_id}", response_model=DocumentDetailOut)
async def get_document_detail(
    document_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DocumentDetailOut:
    service = DocumentService(db)
    doc, jobs = await service.get_document_detail(document_id=document_id, user=user)
    current_ver = next((v for v in doc.versions if v.id == doc.current_version_id), None)
    base = _map_document_out(doc, current_ver)
    return DocumentDetailOut(
        **base.model_dump(),
        versions=[DocumentVersionOut.model_validate(v) for v in doc.versions],
        latest_job_id=jobs[0].id if jobs else None,
        metadata=current_ver.metadata_json if current_ver else {},
    )


@router.patch("/documents/{document_id}", response_model=DocumentOut)
async def update_document(
    document_id: uuid.UUID,
    payload: DocumentUpdateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DocumentOut:
    service = DocumentService(db)
    doc = await service.update_document(
        document_id=document_id,
        user=user,
        classification=payload.classification,
        original_filename=payload.original_filename,
    )
    current_ver = next((v for v in doc.versions if v.id == doc.current_version_id), None)
    return _map_document_out(doc, current_ver)


@router.post(
    "/documents/{document_id}/versions",
    response_model=DocumentUploadItemOut,
    status_code=status.HTTP_202_ACCEPTED,
)
async def upload_document_version(
    document_id: uuid.UUID,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DocumentUploadItemOut:
    service = DocumentService(db)
    return await service.upload_new_version(document_id=document_id, user=user, file=file)


@router.post(
    "/documents/{document_id}/reprocess",
    response_model=IngestionJobOut,
    status_code=status.HTTP_202_ACCEPTED,
)
async def reprocess_document(
    document_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> IngestionJobOut:
    service = DocumentService(db)
    job = await service.reprocess_document(document_id=document_id, user=user)
    loaded = await service.get_ingestion_job(job_id=job.id, user=user)
    return IngestionJobOut.model_validate(loaded)


@router.get("/documents/{document_id}/preview", response_model=DocumentPreviewResponse)
async def preview_document(
    document_id: uuid.UUID,
    version_id: uuid.UUID | None = Query(default=None),
    page_from: int = Query(default=1, ge=1),
    page_to: int = Query(default=10, ge=1),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DocumentPreviewResponse:
    service = DocumentService(db)
    return await service.preview_document(
        document_id=document_id,
        user=user,
        version_id=version_id,
        page_from=page_from,
        page_to=page_to,
    )


@router.get("/documents/{document_id}/download")
async def download_document(
    document_id: uuid.UUID,
    version_id: uuid.UUID | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    service = DocumentService(db)
    file_path, filename, mime_type = await service.get_download_path(
        document_id=document_id, user=user, version_id=version_id
    )
    return FileResponse(path=file_path, filename=filename, media_type=mime_type)


@router.delete("/documents/{document_id}", response_model=MessageResponse)
async def delete_document(
    document_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    service = DocumentService(db)
    await service.delete_document(document_id=document_id, user=user)
    return MessageResponse(message="Document deleted and purged from active retrieval indexes.")


@router.get("/documents/{document_id}/jobs", response_model=list[IngestionJobOut])
async def list_document_jobs(
    document_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[IngestionJobOut]:
    service = DocumentService(db)
    _, jobs = await service.get_document_detail(document_id=document_id, user=user)
    return [IngestionJobOut.model_validate(j) for j in jobs]


@router.get("/ingestion/{job_id}", response_model=IngestionJobOut)
async def get_ingestion_job(
    job_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> IngestionJobOut:
    service = DocumentService(db)
    job = await service.get_ingestion_job(job_id=job_id, user=user)
    return IngestionJobOut.model_validate(job)
