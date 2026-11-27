"""Workspace management and multi-tenant membership RBAC service."""

from __future__ import annotations

import re
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.integrations.neo4j.client import upsert_workspace_node
from app.models.enums import ROLE_WEIGHT, UserRole
from app.models.identity import User, Workspace, WorkspaceMember
from app.repositories.auth_repo import AuthRepository
from app.repositories.workspace_repo import WorkspaceRepository
from app.services.audit_service import AuditService


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug[:60] or f"ws-{uuid.uuid4().hex[:6]}"


class WorkspaceService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.ws_repo = WorkspaceRepository(db)
        self.auth_repo = AuthRepository(db)
        self.audit = AuditService(db)
        self.settings = get_settings()

    async def assert_access(
        self,
        *,
        workspace_id: uuid.UUID,
        user: User,
        min_role: UserRole = UserRole.VIEWER,
    ) -> tuple[Workspace, WorkspaceMember]:
        workspace = await self.ws_repo.get_workspace_by_id(workspace_id)
        if workspace is None or workspace.organization_id != user.organization_id:
            # Never leak whether a workspace exists in another organization
            raise NotFoundError("Workspace not found.")

        membership = await self.ws_repo.get_membership(workspace_id, user.id)
        if membership is None:
            raise ForbiddenError("You do not have access to this workspace.")
        if ROLE_WEIGHT[membership.role] < ROLE_WEIGHT[min_role]:
            raise ForbiddenError(
                f"Operation requires at least '{min_role.value}' role in this workspace."
            )
        return workspace, membership

    async def list_for_user(self, user: User) -> list[tuple[Workspace, WorkspaceMember]]:
        return await self.ws_repo.list_user_workspaces(user.id)

    async def create_workspace(
        self,
        *,
        user: User,
        name: str,
        description: str | None = None,
        default_llm_model: str | None = None,
        default_embedding_model: str | None = None,
        default_embedding_dim: int | None = None,
        chunk_size: int = 900,
        chunk_overlap: int = 150,
    ) -> tuple[Workspace, WorkspaceMember]:
        if user.role != UserRole.ADMIN:
            raise ForbiddenError("Only organization administrators can create workspaces.")
        if chunk_overlap >= chunk_size:
            raise ValidationError("chunk_overlap must be strictly smaller than chunk_size.")

        base_slug = _slugify(name)
        slug = base_slug
        if await self.ws_repo.get_workspace_by_slug(user.organization_id, slug) is not None:
            slug = f"{base_slug}-{uuid.uuid4().hex[:5]}"

        ws = Workspace(
            organization_id=user.organization_id,
            name=name.strip(),
            slug=slug,
            description=description,
            default_llm_model=default_llm_model or self.settings.ollama_llm_model,
            default_embedding_model=default_embedding_model or self.settings.ollama_embedding_model,
            default_embedding_dim=default_embedding_dim or self.settings.ollama_embedding_dim,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            created_by=user.id,
        )
        await self.ws_repo.create_workspace(ws)
        membership = await self.ws_repo.add_member(
            WorkspaceMember(workspace_id=ws.id, user_id=user.id, role=UserRole.ADMIN)
        )
        await upsert_workspace_node(
            workspace_id=ws.id, organization_id=user.organization_id, name=ws.name
        )
        await self.audit.record(
            action="workspace.create",
            organization_id=user.organization_id,
            workspace_id=ws.id,
            user_id=user.id,
            resource_type="workspace",
            resource_id=ws.id,
        )
        return ws, membership

    async def update_workspace(
        self, *, workspace_id: uuid.UUID, user: User, updates: dict
    ) -> tuple[Workspace, WorkspaceMember]:
        ws, membership = await self.assert_access(
            workspace_id=workspace_id, user=user, min_role=UserRole.ADMIN
        )
        new_chunk_size = updates.get("chunk_size") or ws.chunk_size
        new_overlap = (
            updates["chunk_overlap"] if updates.get("chunk_overlap") is not None else ws.chunk_overlap
        )
        if new_overlap >= new_chunk_size:
            raise ValidationError("chunk_overlap must be strictly smaller than chunk_size.")

        for field, value in updates.items():
            if value is not None and hasattr(ws, field):
                setattr(ws, field, value)
        await self.db.flush()
        await upsert_workspace_node(
            workspace_id=ws.id, organization_id=ws.organization_id, name=ws.name
        )
        await self.audit.record(
            action="workspace.update",
            organization_id=user.organization_id,
            workspace_id=ws.id,
            user_id=user.id,
            resource_type="workspace",
            resource_id=ws.id,
        )
        return ws, membership

    async def add_member(
        self, *, workspace_id: uuid.UUID, actor: User, email: str, role: UserRole
    ) -> tuple[WorkspaceMember, User]:
        ws, _ = await self.assert_access(
            workspace_id=workspace_id, user=actor, min_role=UserRole.ADMIN
        )
        target = await self.auth_repo.get_user_by_email(email)
        if target is None or target.organization_id != ws.organization_id:
            raise NotFoundError("User not found in your organization.")

        existing = await self.ws_repo.get_membership(workspace_id, target.id)
        if existing is not None:
            raise ConflictError("User is already a member of this workspace.")

        member = await self.ws_repo.add_member(
            WorkspaceMember(workspace_id=workspace_id, user_id=target.id, role=role)
        )
        await self.audit.record(
            action="workspace.member_added",
            organization_id=actor.organization_id,
            workspace_id=workspace_id,
            user_id=actor.id,
            resource_type="user",
            resource_id=target.id,
            metadata={"assigned_role": role.value},
        )
        return member, target

    async def list_members(
        self, *, workspace_id: uuid.UUID, actor: User
    ) -> list[tuple[WorkspaceMember, User]]:
        await self.assert_access(workspace_id=workspace_id, user=actor, min_role=UserRole.VIEWER)
        return await self.ws_repo.list_members(workspace_id)

    async def update_member_role(
        self, *, workspace_id: uuid.UUID, target_user_id: uuid.UUID, actor: User, role: UserRole
    ) -> tuple[WorkspaceMember, User]:
        await self.assert_access(workspace_id=workspace_id, user=actor, min_role=UserRole.ADMIN)
        member = await self.ws_repo.get_membership(workspace_id, target_user_id)
        if member is None:
            raise NotFoundError("Workspace member not found.")
        target = await self.auth_repo.get_user_by_id(target_user_id)
        if target is None:
            raise NotFoundError("User not found.")
        member.role = role
        await self.db.flush()
        await self.audit.record(
            action="workspace.member_role_updated",
            organization_id=actor.organization_id,
            workspace_id=workspace_id,
            user_id=actor.id,
            resource_type="user",
            resource_id=target_user_id,
            metadata={"new_role": role.value},
        )
        return member, target

    async def remove_member(
        self, *, workspace_id: uuid.UUID, target_user_id: uuid.UUID, actor: User
    ) -> None:
        await self.assert_access(workspace_id=workspace_id, user=actor, min_role=UserRole.ADMIN)
        if target_user_id == actor.id:
            raise ValidationError("Administrators cannot remove themselves from a workspace.")
        member = await self.ws_repo.get_membership(workspace_id, target_user_id)
        if member is None:
            raise NotFoundError("Workspace member not found.")
        await self.ws_repo.delete_member(member)
        await self.audit.record(
            action="workspace.member_removed",
            organization_id=actor.organization_id,
            workspace_id=workspace_id,
            user_id=actor.id,
            resource_type="user",
            resource_id=target_user_id,
        )
