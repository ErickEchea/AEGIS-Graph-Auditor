"""Workspace and workspace membership RBAC repository."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.identity import User, Workspace, WorkspaceMember


class WorkspaceRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def create_workspace(self, workspace: Workspace) -> Workspace:
        self.db.add(workspace)
        await self.db.flush()
        return workspace

    async def add_member(self, member: WorkspaceMember) -> WorkspaceMember:
        self.db.add(member)
        await self.db.flush()
        return member

    async def get_workspace_by_id(self, workspace_id: uuid.UUID) -> Workspace | None:
        res = await self.db.execute(select(Workspace).where(Workspace.id == workspace_id))
        return res.scalar_one_or_none()

    async def get_workspace_by_slug(
        self, organization_id: uuid.UUID, slug: str
    ) -> Workspace | None:
        res = await self.db.execute(
            select(Workspace).where(
                Workspace.organization_id == organization_id, Workspace.slug == slug
            )
        )
        return res.scalar_one_or_none()

    async def get_membership(
        self, workspace_id: uuid.UUID, user_id: uuid.UUID
    ) -> WorkspaceMember | None:
        res = await self.db.execute(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.user_id == user_id,
            )
        )
        return res.scalar_one_or_none()

    async def list_user_workspaces(self, user_id: uuid.UUID) -> list[tuple[Workspace, WorkspaceMember]]:
        res = await self.db.execute(
            select(Workspace, WorkspaceMember)
            .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
            .where(WorkspaceMember.user_id == user_id)
            .order_by(Workspace.created_at.asc())
        )
        return [(row[0], row[1]) for row in res.all()]

    async def list_members(self, workspace_id: uuid.UUID) -> list[tuple[WorkspaceMember, User]]:
        res = await self.db.execute(
            select(WorkspaceMember, User)
            .join(User, User.id == WorkspaceMember.user_id)
            .where(WorkspaceMember.workspace_id == workspace_id)
            .order_by(WorkspaceMember.created_at.asc())
        )
        return [(row[0], row[1]) for row in res.all()]

    async def delete_member(self, member: WorkspaceMember) -> None:
        await self.db.delete(member)
        await self.db.flush()
