"""Workspace-isolated project lifecycle service."""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError
from app.integrations.neo4j.client import upsert_project_node
from app.models.documents import Project
from app.models.enums import ProjectStatus, UserRole
from app.models.identity import User
from app.repositories.project_repo import ProjectRepository
from app.services.audit_service import AuditService
from app.services.workspace_service import WorkspaceService


class ProjectService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repo = ProjectRepository(db)
        self.ws_service = WorkspaceService(db)
        self.audit = AuditService(db)

    async def assert_project_access(
        self, *, project_id: uuid.UUID, user: User, min_role: UserRole = UserRole.VIEWER
    ) -> Project:
        project = await self.repo.get_by_id(project_id)
        if project is None:
            raise NotFoundError("Project not found.")
        await self.ws_service.assert_access(
            workspace_id=project.workspace_id, user=user, min_role=min_role
        )
        return project

    async def create_project(
        self,
        *,
        workspace_id: uuid.UUID,
        user: User,
        name: str,
        code: str,
        description: str | None = None,
    ) -> Project:
        await self.ws_service.assert_access(
            workspace_id=workspace_id, user=user, min_role=UserRole.ANALYST
        )
        normalized_code = code.strip().upper()
        if await self.repo.get_by_code(workspace_id, normalized_code) is not None:
            raise ConflictError(
                f"A project with code '{normalized_code}' already exists in this workspace.",
                code="PROJECT_CODE_EXISTS",
            )

        project = Project(
            workspace_id=workspace_id,
            name=name.strip(),
            code=normalized_code,
            description=description,
            status=ProjectStatus.ACTIVE,
            created_by=user.id,
        )
        await self.repo.create(project)
        await upsert_project_node(
            project_id=project.id,
            workspace_id=workspace_id,
            name=project.name,
            code=project.code,
            status=project.status.value,
        )
        await self.audit.record(
            action="project.create",
            organization_id=user.organization_id,
            workspace_id=workspace_id,
            user_id=user.id,
            resource_type="project",
            resource_id=project.id,
            metadata={"code": project.code},
        )
        return project

    async def list_projects(
        self,
        *,
        workspace_id: uuid.UUID,
        user: User,
        page: int = 1,
        page_size: int = 20,
        search: str | None = None,
        status: ProjectStatus | None = None,
    ) -> tuple[list[tuple[Project, int]], int]:
        await self.ws_service.assert_access(
            workspace_id=workspace_id, user=user, min_role=UserRole.VIEWER
        )
        return await self.repo.list_by_workspace(
            workspace_id, page=page, page_size=page_size, search=search, status=status
        )

    async def get_project(self, *, project_id: uuid.UUID, user: User) -> tuple[Project, int]:
        project = await self.assert_project_access(
            project_id=project_id, user=user, min_role=UserRole.VIEWER
        )
        doc_count = await self.repo.count_documents(project.id)
        return project, doc_count

    async def update_project(
        self, *, project_id: uuid.UUID, user: User, updates: dict
    ) -> tuple[Project, int]:
        project = await self.assert_project_access(
            project_id=project_id, user=user, min_role=UserRole.ANALYST
        )
        for field, value in updates.items():
            if value is not None and hasattr(project, field):
                setattr(project, field, value)
        await self.db.flush()
        await upsert_project_node(
            project_id=project.id,
            workspace_id=project.workspace_id,
            name=project.name,
            code=project.code,
            status=project.status.value,
        )
        await self.audit.record(
            action="project.update",
            organization_id=user.organization_id,
            workspace_id=project.workspace_id,
            user_id=user.id,
            resource_type="project",
            resource_id=project.id,
        )
        doc_count = await self.repo.count_documents(project.id)
        return project, doc_count

    async def delete_project(self, *, project_id: uuid.UUID, user: User) -> None:
        project = await self.assert_project_access(
            project_id=project_id, user=user, min_role=UserRole.ADMIN
        )
        ws_id = project.workspace_id
        await self.repo.delete(project)
        await self.audit.record(
            action="project.delete",
            organization_id=user.organization_id,
            workspace_id=ws_id,
            user_id=user.id,
            resource_type="project",
            resource_id=project_id,
        )
