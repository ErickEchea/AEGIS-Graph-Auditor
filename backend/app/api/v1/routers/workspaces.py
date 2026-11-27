"""Workspace and member RBAC management endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.dependencies.auth import get_current_user, rate_limit_api
from app.core.database import get_db
from app.models.identity import User
from app.schemas.common import MessageResponse
from app.schemas.workspaces import (
    WorkspaceCreate,
    WorkspaceMemberAdd,
    WorkspaceMemberOut,
    WorkspaceMemberRoleUpdate,
    WorkspaceOut,
    WorkspaceUpdate,
)
from app.services.workspace_service import WorkspaceService

router = APIRouter(prefix="/workspaces", tags=["Workspaces"], dependencies=[Depends(rate_limit_api)])


@router.get("", response_model=list[WorkspaceOut])
async def list_workspaces(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[WorkspaceOut]:
    service = WorkspaceService(db)
    rows = await service.list_for_user(user)
    return [
        WorkspaceOut.model_validate(ws).model_copy(update={"my_role": member.role})
        for ws, member in rows
    ]


@router.post("", response_model=WorkspaceOut, status_code=status.HTTP_201_CREATED)
async def create_workspace(
    payload: WorkspaceCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> WorkspaceOut:
    service = WorkspaceService(db)
    ws, member = await service.create_workspace(
        user=user,
        name=payload.name,
        description=payload.description,
        default_llm_model=payload.default_llm_model,
        default_embedding_model=payload.default_embedding_model,
        default_embedding_dim=payload.default_embedding_dim,
        chunk_size=payload.chunk_size,
        chunk_overlap=payload.chunk_overlap,
    )
    return WorkspaceOut.model_validate(ws).model_copy(update={"my_role": member.role})


@router.get("/{workspace_id}", response_model=WorkspaceOut)
async def get_workspace(
    workspace_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> WorkspaceOut:
    service = WorkspaceService(db)
    ws, member = await service.assert_access(workspace_id=workspace_id, user=user)
    return WorkspaceOut.model_validate(ws).model_copy(update={"my_role": member.role})


@router.patch("/{workspace_id}", response_model=WorkspaceOut)
async def update_workspace(
    workspace_id: uuid.UUID,
    payload: WorkspaceUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> WorkspaceOut:
    service = WorkspaceService(db)
    ws, member = await service.update_workspace(
        workspace_id=workspace_id,
        user=user,
        updates=payload.model_dump(exclude_unset=True),
    )
    return WorkspaceOut.model_validate(ws).model_copy(update={"my_role": member.role})


@router.get("/{workspace_id}/members", response_model=list[WorkspaceMemberOut])
async def list_workspace_members(
    workspace_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[WorkspaceMemberOut]:
    service = WorkspaceService(db)
    rows = await service.list_members(workspace_id=workspace_id, actor=user)
    return [
        WorkspaceMemberOut(
            user_id=target.id,
            email=target.email,
            full_name=target.full_name,
            role=member.role,
            joined_at=member.created_at,
        )
        for member, target in rows
    ]


@router.post(
    "/{workspace_id}/members",
    response_model=WorkspaceMemberOut,
    status_code=status.HTTP_201_CREATED,
)
async def add_workspace_member(
    workspace_id: uuid.UUID,
    payload: WorkspaceMemberAdd,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> WorkspaceMemberOut:
    service = WorkspaceService(db)
    member, target = await service.add_member(
        workspace_id=workspace_id, actor=user, email=payload.email, role=payload.role
    )
    return WorkspaceMemberOut(
        user_id=target.id,
        email=target.email,
        full_name=target.full_name,
        role=member.role,
        joined_at=member.created_at,
    )


@router.patch("/{workspace_id}/members/{target_user_id}", response_model=WorkspaceMemberOut)
async def update_workspace_member_role(
    workspace_id: uuid.UUID,
    target_user_id: uuid.UUID,
    payload: WorkspaceMemberRoleUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> WorkspaceMemberOut:
    service = WorkspaceService(db)
    member, target = await service.update_member_role(
        workspace_id=workspace_id,
        target_user_id=target_user_id,
        actor=user,
        role=payload.role,
    )
    return WorkspaceMemberOut(
        user_id=target.id,
        email=target.email,
        full_name=target.full_name,
        role=member.role,
        joined_at=member.created_at,
    )


@router.delete("/{workspace_id}/members/{target_user_id}", response_model=MessageResponse)
async def remove_workspace_member(
    workspace_id: uuid.UUID,
    target_user_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    service = WorkspaceService(db)
    await service.remove_member(
        workspace_id=workspace_id, target_user_id=target_user_id, actor=user
    )
    return MessageResponse(message="Member removed from workspace.")
