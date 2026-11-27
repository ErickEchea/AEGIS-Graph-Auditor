"""Workspace-scoped documents, immutable versions, and ingestion jobs repository."""

from __future__ import annotations

import uuid

from sqlalchemy import asc, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.documents import Document, DocumentVersion, IngestionJob, IngestionJobEvent
from app.models.enums import DocumentClassification, PipelineStatus


class DocumentRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def create_document(self, doc: Document) -> Document:
        self.db.add(doc)
        await self.db.flush()
        return doc

    async def create_version(self, version: DocumentVersion) -> DocumentVersion:
        self.db.add(version)
        await self.db.flush()
        return version

    async def create_job(self, job: IngestionJob) -> IngestionJob:
        self.db.add(job)
        await self.db.flush()
        return job

    async def create_job_event(self, event: IngestionJobEvent) -> IngestionJobEvent:
        self.db.add(event)
        await self.db.flush()
        return event

    async def find_duplicate_in_project(
        self, workspace_id: uuid.UUID, project_id: uuid.UUID, sha256_hash: str
    ) -> DocumentVersion | None:
        res = await self.db.execute(
            select(DocumentVersion)
            .join(Document, Document.id == DocumentVersion.document_id)
            .where(
                DocumentVersion.workspace_id == workspace_id,
                DocumentVersion.project_id == project_id,
                DocumentVersion.sha256_hash == sha256_hash,
                Document.is_deleted.is_(False),
            )
            .limit(1)
        )
        return res.scalar_one_or_none()

    async def get_document_by_id(
        self, document_id: uuid.UUID, *, include_deleted: bool = False
    ) -> Document | None:
        stmt = (
            select(Document)
            .options(selectinload(Document.versions))
            .where(Document.id == document_id)
        )
        if not include_deleted:
            stmt = stmt.where(Document.is_deleted.is_(False))
        res = await self.db.execute(stmt)
        return res.scalar_one_or_none()

    async def get_version_by_id(self, version_id: uuid.UUID) -> DocumentVersion | None:
        res = await self.db.execute(
            select(DocumentVersion).where(DocumentVersion.id == version_id)
        )
        return res.scalar_one_or_none()

    async def get_max_version_number(self, document_id: uuid.UUID) -> int:
        res = await self.db.execute(
            select(func.coalesce(func.max(DocumentVersion.version_number), 0)).where(
                DocumentVersion.document_id == document_id
            )
        )
        return int(res.scalar() or 0)

    async def list_documents(
        self,
        *,
        workspace_id: uuid.UUID,
        project_id: uuid.UUID | None = None,
        page: int = 1,
        page_size: int = 20,
        search: str | None = None,
        status: PipelineStatus | None = None,
        classification: DocumentClassification | None = None,
        sort_by: str = "created_at",
        sort_order: str = "desc",
    ) -> tuple[list[tuple[Document, DocumentVersion | None]], int]:
        base = select(Document).where(
            Document.workspace_id == workspace_id, Document.is_deleted.is_(False)
        )
        if project_id is not None:
            base = base.where(Document.project_id == project_id)
        if status is not None:
            base = base.where(Document.status == status)
        if classification is not None:
            base = base.where(Document.classification == classification)
        if search:
            base = base.where(Document.original_filename.ilike(f"%{search.strip()}%"))

        total = int((await self.db.execute(select(func.count()).select_from(base.subquery()))).scalar() or 0)

        sort_map = {
            "created_at": Document.created_at,
            "updated_at": Document.updated_at,
            "filename": Document.original_filename,
            "status": Document.status,
        }
        sort_col = sort_map.get(sort_by, Document.created_at)
        order_expr = asc(sort_col) if sort_order.lower() == "asc" else desc(sort_col)

        stmt = (
            select(Document, DocumentVersion)
            .outerjoin(DocumentVersion, DocumentVersion.id == Document.current_version_id)
            .where(Document.workspace_id == workspace_id, Document.is_deleted.is_(False))
        )
        if project_id is not None:
            stmt = stmt.where(Document.project_id == project_id)
        if status is not None:
            stmt = stmt.where(Document.status == status)
        if classification is not None:
            stmt = stmt.where(Document.classification == classification)
        if search:
            stmt = stmt.where(Document.original_filename.ilike(f"%{search.strip()}%"))

        stmt = stmt.order_by(order_expr).offset((page - 1) * page_size).limit(page_size)
        rows = (await self.db.execute(stmt)).all()
        return [(row[0], row[1]) for row in rows], total

    async def get_job_by_id(self, job_id: uuid.UUID) -> IngestionJob | None:
        res = await self.db.execute(
            select(IngestionJob)
            .options(selectinload(IngestionJob.events))
            .where(IngestionJob.id == job_id)
        )
        return res.scalar_one_or_none()

    async def list_document_jobs(self, document_id: uuid.UUID) -> list[IngestionJob]:
        res = await self.db.execute(
            select(IngestionJob)
            .options(selectinload(IngestionJob.events))
            .where(IngestionJob.document_id == document_id)
            .order_by(IngestionJob.created_at.desc())
            .limit(25)
        )
        return list(res.scalars().all())
