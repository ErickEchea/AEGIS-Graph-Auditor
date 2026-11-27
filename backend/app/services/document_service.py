"""Secure document management, versioning, preview extraction, and controlled deletion service."""

from __future__ import annotations

import io
import uuid
from datetime import UTC, datetime
from pathlib import Path

import docx as python_docx
import fitz  # PyMuPDF
from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.integrations.antivirus.base import get_antivirus_adapter
from app.integrations.neo4j.client import mark_document_deleted_in_graph
from app.models.documents import Document, DocumentVersion, IngestionJob, IngestionJobEvent
from app.models.enums import DocumentClassification, PipelineStatus, UserRole
from app.models.identity import User
from app.repositories.document_repo import DocumentRepository
from app.schemas.documents import (
    DocumentPreviewPage,
    DocumentPreviewResponse,
    DocumentUploadItemOut,
)
from app.security.file_validator import validate_document_upload
from app.security.storage import IsolatedFileStorage
from app.services.audit_service import AuditService
from app.services.project_service import ProjectService
from app.services.workspace_service import WorkspaceService


def _quick_inspect_pages(extension: str, content: bytes) -> tuple[int, dict]:
    """Extracts page count and lightweight metadata safely upon upload."""
    if extension == "pdf":
        try:
            with fitz.open(stream=content, filetype="pdf") as pdf_doc:
                meta = pdf_doc.metadata or {}
                return pdf_doc.page_count, {
                    "pdf_title": meta.get("title") or "",
                    "pdf_author": meta.get("author") or "",
                    "pdf_creator": meta.get("creator") or "",
                }
        except Exception as exc:
            raise ValidationError(f"Unreadable or corrupted PDF structure: {type(exc).__name__}") from exc

    if extension == "docx":
        try:
            doc = python_docx.Document(io.BytesIO(content))
            paragraphs = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
            total_chars = sum(len(p) for p in paragraphs)
            est_pages = max(1, (total_chars // 2600) + 1)
            return est_pages, {
                "paragraph_count": len(paragraphs),
                "table_count": len(doc.tables),
            }
        except Exception as exc:
            raise ValidationError(f"Unreadable or corrupted DOCX document: {type(exc).__name__}") from exc

    text = content.decode("utf-8", errors="replace")
    est_pages = max(1, (len(text) // 3000) + 1)
    return est_pages, {"char_count": len(text), "line_count": text.count("\n") + 1}


def _extract_preview_pages(
    extension: str, content: bytes, *, page_from: int, page_to: int
) -> tuple[int, list[DocumentPreviewPage]]:
    pages: list[DocumentPreviewPage] = []
    if extension == "pdf":
        with fitz.open(stream=content, filetype="pdf") as pdf_doc:
            total = pdf_doc.page_count
            start_idx = max(1, page_from)
            end_idx = min(total, page_to)
            for pno in range(start_idx, end_idx + 1):
                txt = pdf_doc[pno - 1].get_text("text") or ""
                pages.append(
                    DocumentPreviewPage(page_number=pno, text=txt, char_count=len(txt))
                )
            return total, pages

    if extension == "docx":
        doc = python_docx.Document(io.BytesIO(content))
        blocks = [p.text for p in doc.paragraphs if p.text.strip()]
        for table in doc.tables:
            for row in table.rows:
                row_text = " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
                if row_text:
                    blocks.append(row_text)
        full_text = "\n\n".join(blocks)
        chunk_len = 3000
        segments = [full_text[i : i + chunk_len] for i in range(0, max(len(full_text), 1), chunk_len)]
        total = max(len(segments), 1)
        for pno in range(max(1, page_from), min(total, page_to) + 1):
            seg = segments[pno - 1]
            pages.append(DocumentPreviewPage(page_number=pno, text=seg, char_count=len(seg)))
        return total, pages

    text = content.decode("utf-8", errors="replace")
    chunk_len = 3000
    segments = [text[i : i + chunk_len] for i in range(0, max(len(text), 1), chunk_len)]
    total = max(len(segments), 1)
    for pno in range(max(1, page_from), min(total, page_to) + 1):
        seg = segments[pno - 1]
        pages.append(DocumentPreviewPage(page_number=pno, text=seg, char_count=len(seg)))
    return total, pages


class DocumentService:
    def __init__(self, db: AsyncSession, storage: IsolatedFileStorage | None = None) -> None:
        self.db = db
        self.repo = DocumentRepository(db)
        self.project_service = ProjectService(db)
        self.ws_service = WorkspaceService(db)
        self.storage = storage or IsolatedFileStorage()
        self.av = get_antivirus_adapter()
        self.audit = AuditService(db)

    async def assert_document_access(
        self, *, document_id: uuid.UUID, user: User, min_role: UserRole = UserRole.VIEWER
    ) -> Document:
        doc = await self.repo.get_document_by_id(document_id, include_deleted=False)
        if doc is None:
            raise NotFoundError("Document not found.")
        await self.ws_service.assert_access(
            workspace_id=doc.workspace_id, user=user, min_role=min_role
        )
        return doc

    async def _enqueue_ingestion_job(self, job: IngestionJob) -> None:
        """Commits job row before Celery dispatch so the worker never races uncommitted DB state."""
        await self.db.commit()
        try:
            from app.workers.tasks.ingestion_tasks import process_document_version

            async_result = process_document_version.delay(str(job.id))
            job.celery_task_id = async_result.id
            await self.db.commit()
        except ImportError:
            return
        except Exception:
            # Keep job safely persisted as QUEUED even if broker is temporarily offline
            return

    async def upload_documents(
        self,
        *,
        project_id: uuid.UUID,
        user: User,
        files: list[UploadFile],
        classification: DocumentClassification = DocumentClassification.OTHER,
    ) -> list[DocumentUploadItemOut]:
        if not files:
            raise ValidationError("At least one document file must be provided.")
        if len(files) > 25:
            raise ValidationError("Maximum 25 files per batch upload.")

        project = await self.project_service.assert_project_access(
            project_id=project_id, user=user, min_role=UserRole.ANALYST
        )
        results: list[DocumentUploadItemOut] = []

        for upload in files:
            content = await upload.read()
            validated = validate_document_upload(upload.filename or "", content)
            av_result = self.av.scan_bytes(content)

            existing_dup = await self.repo.find_duplicate_in_project(
                project.workspace_id, project.id, validated.sha256_hash
            )
            if existing_dup is not None:
                results.append(
                    DocumentUploadItemOut(
                        document_id=existing_dup.document_id,
                        version_id=existing_dup.id,
                        job_id=None,
                        original_filename=validated.sanitized_filename,
                        sha256_hash=validated.sha256_hash,
                        status=existing_dup.status,
                        is_duplicate=True,
                        duplicate_of_document_id=existing_dup.document_id,
                    )
                )
                continue

            page_count, extracted_meta = _quick_inspect_pages(validated.extension, content)
            extracted_meta["antivirus_engine"] = av_result.engine

            storage_key = self.storage.save_document_bytes(
                workspace_id=project.workspace_id,
                extension=validated.extension,
                content=content,
            )

            doc = Document(
                workspace_id=project.workspace_id,
                project_id=project.id,
                original_filename=validated.sanitized_filename,
                classification=classification,
                status=PipelineStatus.QUEUED,
                uploaded_by=user.id,
            )
            await self.repo.create_document(doc)

            version = DocumentVersion(
                document_id=doc.id,
                workspace_id=project.workspace_id,
                project_id=project.id,
                version_number=1,
                storage_key=storage_key,
                verified_mime_type=validated.verified_mime_type,
                file_extension=validated.extension,
                file_size_bytes=validated.size_bytes,
                sha256_hash=validated.sha256_hash,
                page_count=page_count,
                status=PipelineStatus.QUEUED,
                metadata_json=extracted_meta,
                uploaded_by=user.id,
            )
            await self.repo.create_version(version)
            doc.current_version_id = version.id

            job = IngestionJob(
                workspace_id=project.workspace_id,
                project_id=project.id,
                document_id=doc.id,
                document_version_id=version.id,
                status=PipelineStatus.QUEUED,
                current_stage="QUEUED",
                progress_pct=0,
                created_by=user.id,
            )
            await self.repo.create_job(job)
            await self.repo.create_job_event(
                IngestionJobEvent(
                    job_id=job.id,
                    stage="QUEUED",
                    status="ok",
                    message=f"Document '{doc.original_filename}' validated (SHA-256 verified) and queued for ingestion.",
                    details_json={"sha256": validated.sha256_hash, "pages": page_count},
                )
            )
            await self.db.flush()
            await self._enqueue_ingestion_job(job)

            await self.audit.record(
                action="document.upload",
                organization_id=user.organization_id,
                workspace_id=project.workspace_id,
                user_id=user.id,
                resource_type="document",
                resource_id=doc.id,
                metadata={
                    "filename": doc.original_filename,
                    "mime": validated.verified_mime_type,
                    "size_bytes": validated.size_bytes,
                    "version": 1,
                },
            )
            results.append(
                DocumentUploadItemOut(
                    document_id=doc.id,
                    version_id=version.id,
                    job_id=job.id,
                    original_filename=doc.original_filename,
                    sha256_hash=validated.sha256_hash,
                    status=PipelineStatus.QUEUED,
                    is_duplicate=False,
                )
            )
        return results

    async def upload_new_version(
        self, *, document_id: uuid.UUID, user: User, file: UploadFile
    ) -> DocumentUploadItemOut:
        doc = await self.assert_document_access(
            document_id=document_id, user=user, min_role=UserRole.ANALYST
        )
        content = await file.read()
        validated = validate_document_upload(file.filename or doc.original_filename, content)
        av_result = self.av.scan_bytes(content)

        current = (
            await self.repo.get_version_by_id(doc.current_version_id)
            if doc.current_version_id
            else None
        )
        if current and current.sha256_hash == validated.sha256_hash:
            raise ConflictError(
                "Uploaded version is byte-identical (same SHA-256) to the current version.",
                code="IDENTICAL_VERSION",
            )

        page_count, extracted_meta = _quick_inspect_pages(validated.extension, content)
        extracted_meta["antivirus_engine"] = av_result.engine
        storage_key = self.storage.save_document_bytes(
            workspace_id=doc.workspace_id, extension=validated.extension, content=content
        )
        next_num = (await self.repo.get_max_version_number(doc.id)) + 1

        version = DocumentVersion(
            document_id=doc.id,
            workspace_id=doc.workspace_id,
            project_id=doc.project_id,
            version_number=next_num,
            storage_key=storage_key,
            verified_mime_type=validated.verified_mime_type,
            file_extension=validated.extension,
            file_size_bytes=validated.size_bytes,
            sha256_hash=validated.sha256_hash,
            page_count=page_count,
            status=PipelineStatus.QUEUED,
            metadata_json=extracted_meta,
            uploaded_by=user.id,
        )
        await self.repo.create_version(version)
        doc.current_version_id = version.id
        doc.status = PipelineStatus.QUEUED

        job = IngestionJob(
            workspace_id=doc.workspace_id,
            project_id=doc.project_id,
            document_id=doc.id,
            document_version_id=version.id,
            status=PipelineStatus.QUEUED,
            current_stage="QUEUED",
            progress_pct=0,
            created_by=user.id,
        )
        await self.repo.create_job(job)
        await self.repo.create_job_event(
            IngestionJobEvent(
                job_id=job.id,
                stage="QUEUED",
                status="ok",
                message=f"Version {next_num} uploaded and queued for ingestion.",
                details_json={"version_number": next_num, "sha256": validated.sha256_hash},
            )
        )
        await self.db.flush()
        await self._enqueue_ingestion_job(job)

        await self.audit.record(
            action="document.version_upload",
            organization_id=user.organization_id,
            workspace_id=doc.workspace_id,
            user_id=user.id,
            resource_type="document",
            resource_id=doc.id,
            metadata={"version_number": next_num},
        )
        return DocumentUploadItemOut(
            document_id=doc.id,
            version_id=version.id,
            job_id=job.id,
            original_filename=doc.original_filename,
            sha256_hash=validated.sha256_hash,
            status=PipelineStatus.QUEUED,
            is_duplicate=False,
        )

    async def list_documents(
        self,
        *,
        workspace_id: uuid.UUID,
        user: User,
        project_id: uuid.UUID | None = None,
        page: int = 1,
        page_size: int = 20,
        search: str | None = None,
        status: PipelineStatus | None = None,
        classification: DocumentClassification | None = None,
        sort_by: str = "created_at",
        sort_order: str = "desc",
    ) -> tuple[list[tuple[Document, DocumentVersion | None]], int]:
        await self.ws_service.assert_access(
            workspace_id=workspace_id, user=user, min_role=UserRole.VIEWER
        )
        return await self.repo.list_documents(
            workspace_id=workspace_id,
            project_id=project_id,
            page=page,
            page_size=page_size,
            search=search,
            status=status,
            classification=classification,
            sort_by=sort_by,
            sort_order=sort_order,
        )

    async def get_document_detail(
        self, *, document_id: uuid.UUID, user: User
    ) -> tuple[Document, list[IngestionJob]]:
        doc = await self.assert_document_access(
            document_id=document_id, user=user, min_role=UserRole.VIEWER
        )
        jobs = await self.repo.list_document_jobs(doc.id)
        return doc, jobs

    async def update_document(
        self,
        *,
        document_id: uuid.UUID,
        user: User,
        classification: DocumentClassification | None = None,
        original_filename: str | None = None,
    ) -> Document:
        doc = await self.assert_document_access(
            document_id=document_id, user=user, min_role=UserRole.ANALYST
        )
        if classification is not None:
            doc.classification = classification
        if original_filename is not None:
            doc.original_filename = original_filename.strip()
        await self.db.flush()
        await self.audit.record(
            action="document.update",
            organization_id=user.organization_id,
            workspace_id=doc.workspace_id,
            user_id=user.id,
            resource_type="document",
            resource_id=doc.id,
        )
        return doc

    async def reprocess_document(self, *, document_id: uuid.UUID, user: User) -> IngestionJob:
        doc = await self.assert_document_access(
            document_id=document_id, user=user, min_role=UserRole.ANALYST
        )
        if not doc.current_version_id:
            raise ValidationError("Document has no active version to reprocess.")

        version = await self.repo.get_version_by_id(doc.current_version_id)
        if version is None:
            raise NotFoundError("Active document version not found.")

        doc.status = PipelineStatus.QUEUED
        version.status = PipelineStatus.QUEUED
        job = IngestionJob(
            workspace_id=doc.workspace_id,
            project_id=doc.project_id,
            document_id=doc.id,
            document_version_id=version.id,
            status=PipelineStatus.QUEUED,
            current_stage="QUEUED",
            progress_pct=0,
            created_by=user.id,
        )
        await self.repo.create_job(job)
        await self.repo.create_job_event(
            IngestionJobEvent(
                job_id=job.id,
                stage="QUEUED",
                status="ok",
                message="Reprocessing requested by user.",
                details_json={"version_id": str(version.id)},
            )
        )
        await self.db.flush()
        await self._enqueue_ingestion_job(job)

        await self.audit.record(
            action="document.reprocess",
            organization_id=user.organization_id,
            workspace_id=doc.workspace_id,
            user_id=user.id,
            resource_type="document",
            resource_id=doc.id,
            metadata={"job_id": str(job.id)},
        )
        return job

    async def preview_document(
        self,
        *,
        document_id: uuid.UUID,
        user: User,
        version_id: uuid.UUID | None = None,
        page_from: int = 1,
        page_to: int = 10,
    ) -> DocumentPreviewResponse:
        doc = await self.assert_document_access(
            document_id=document_id, user=user, min_role=UserRole.VIEWER
        )
        target_vid = version_id or doc.current_version_id
        if not target_vid:
            raise NotFoundError("Document version not found.")
        version = await self.repo.get_version_by_id(target_vid)
        if version is None or version.document_id != doc.id:
            raise NotFoundError("Document version not found.")

        content = self.storage.read_bytes(version.storage_key)
        capped_to = min(page_to, page_from + 19)
        total_pages, pages = _extract_preview_pages(
            version.file_extension, content, page_from=page_from, page_to=capped_to
        )
        return DocumentPreviewResponse(
            document_id=doc.id,
            version_id=version.id,
            original_filename=doc.original_filename,
            verified_mime_type=version.verified_mime_type,
            page_count=total_pages,
            pages=pages,
        )

    async def get_download_path(
        self, *, document_id: uuid.UUID, user: User, version_id: uuid.UUID | None = None
    ) -> tuple[Path, str, str]:
        doc = await self.assert_document_access(
            document_id=document_id, user=user, min_role=UserRole.VIEWER
        )
        target_vid = version_id or doc.current_version_id
        if not target_vid:
            raise NotFoundError("Document version not found.")
        version = await self.repo.get_version_by_id(target_vid)
        if version is None or version.document_id != doc.id:
            raise NotFoundError("Document version not found.")

        path = self.storage.get_file_path(version.storage_key)
        await self.audit.record(
            action="document.download",
            organization_id=user.organization_id,
            workspace_id=doc.workspace_id,
            user_id=user.id,
            resource_type="document",
            resource_id=doc.id,
            metadata={"version_id": str(version.id)},
        )
        return path, doc.original_filename, version.verified_mime_type

    async def delete_document(self, *, document_id: uuid.UUID, user: User) -> None:
        doc = await self.assert_document_access(
            document_id=document_id, user=user, min_role=UserRole.ANALYST
        )
        doc.is_deleted = True
        doc.deleted_at = datetime.now(UTC)
        doc.deleted_by = user.id
        await self.db.flush()

        graph_res = await mark_document_deleted_in_graph(
            workspace_id=doc.workspace_id, document_id=doc.id
        )
        await self.audit.record(
            action="document.delete",
            organization_id=user.organization_id,
            workspace_id=doc.workspace_id,
            user_id=user.id,
            resource_type="document",
            resource_id=doc.id,
            metadata=graph_res,
        )

    async def get_ingestion_job(self, *, job_id: uuid.UUID, user: User) -> IngestionJob:
        job = await self.repo.get_job_by_id(job_id)
        if job is None:
            raise NotFoundError("Ingestion job not found.")
        await self.ws_service.assert_access(
            workspace_id=job.workspace_id, user=user, min_role=UserRole.VIEWER
        )
        return job
