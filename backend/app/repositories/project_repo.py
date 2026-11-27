"""Workspace-scoped project repository."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.documents import Document, Project
from app.models.enums import ProjectStatus


class ProjectRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def create(self, project: Project) -> Project:
        self.db.add(project)
        await self.db.flush()
        return project

    async def get_by_id(self, project_id: uuid.UUID) -> Project | None:
        res = await self.db.execute(select(Project).where(Project.id == project_id))
        return res.scalar_one_or_none()

    async def get_by_code(self, workspace_id: uuid.UUID, code: str) -> Project | None:
        res = await self.db.execute(
            select(Project).where(Project.workspace_id == workspace_id, Project.code == code)
        )
        return res.scalar_one_or_none()

    async def list_by_workspace(
        self,
        workspace_id: uuid.UUID,
        *,
        page: int,
        page_size: int,
        search: str | None = None,
        status: ProjectStatus | None = None,
    ) -> tuple[list[tuple[Project, int]], int]:
        base_stmt = select(Project).where(Project.workspace_id == workspace_id)
        if status is not None:
            base_stmt = base_stmt.where(Project.status == status)
        if search:
            pat = f"%{search.strip()}%"
            base_stmt = base_stmt.where((Project.name.ilike(pat)) | (Project.code.ilike(pat)))

        total = int((await self.db.execute(select(func.count()).select_from(base_stmt.subquery()))).scalar() or 0)

        doc_count_sub = (
            select(Document.project_id, func.count(Document.id).label("doc_cnt"))
            .where(Document.workspace_id == workspace_id, Document.is_deleted.is_(False))
            .group_by(Document.project_id)
            .subquery()
        )
        rows_stmt = (
            select(Project, func.coalesce(doc_count_sub.c.doc_cnt, 0))
            .outerjoin(doc_count_sub, doc_count_sub.c.project_id == Project.id)
            .where(Project.workspace_id == workspace_id)
        )
        if status is not None:
            rows_stmt = rows_stmt.where(Project.status == status)
        if search:
            pat = f"%{search.strip()}%"
            rows_stmt = rows_stmt.where((Project.name.ilike(pat)) | (Project.code.ilike(pat)))

        rows_stmt = (
            rows_stmt.order_by(Project.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        rows = (await self.db.execute(rows_stmt)).all()
        return [(row[0], int(row[1])) for row in rows], total

    async def count_documents(self, project_id: uuid.UUID) -> int:
        res = await self.db.execute(
            select(func.count(Document.id)).where(
                Document.project_id == project_id, Document.is_deleted.is_(False)
            )
        )
        return int(res.scalar() or 0)

    async def delete(self, project: Project) -> None:
        await self.db.delete(project)
        await self.db.flush()
