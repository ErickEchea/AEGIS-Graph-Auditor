"""Workspace-scoped project endpoints."""

from __future__ import annotations

import math
import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.dependencies.auth import get_current_user, rate_limit_api
from app.core.database import get_db
from app.models.enums import ProjectStatus
from app.models.identity import User
from app.schemas.common import MessageResponse, PaginatedResponse
from app.schemas.projects import ProjectCreate, ProjectOut, ProjectUpdate
from app.services.project_service import ProjectService

router = APIRouter(tags=["Projects"], dependencies=[Depends(rate_limit_api)])


@router.get("/workspaces/{workspace_id}/projects", response_model=PaginatedResponse[ProjectOut])
async def list_projects(
    workspace_id: uuid.UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    search: str | None = Query(default=None, max_length=120),
    project_status: ProjectStatus | None = Query(default=None, alias="status"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[ProjectOut]:
    service = ProjectService(db)
    rows, total = await service.list_projects(
        workspace_id=workspace_id,
        user=user,
        page=page,
        page_size=page_size,
        search=search,
        status=project_status,
    )
    items = [
        ProjectOut.model_validate(proj).model_copy(update={"document_count": cnt})
        for proj, cnt in rows
    ]
    return PaginatedResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=max(1, math.ceil(total / page_size)),
    )


@router.post(
    "/workspaces/{workspace_id}/projects",
    response_model=ProjectOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_project(
    workspace_id: uuid.UUID,
    payload: ProjectCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProjectOut:
    service = ProjectService(db)
    project = await service.create_project(
        workspace_id=workspace_id,
        user=user,
        name=payload.name,
        code=payload.code,
        description=payload.description,
    )
    return ProjectOut.model_validate(project).model_copy(update={"document_count": 0})


@router.get("/projects/{project_id}", response_model=ProjectOut)
async def get_project(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProjectOut:
    service = ProjectService(db)
    project, cnt = await service.get_project(project_id=project_id, user=user)
    return ProjectOut.model_validate(project).model_copy(update={"document_count": cnt})


@router.patch("/projects/{project_id}", response_model=ProjectOut)
async def update_project(
    project_id: uuid.UUID,
    payload: ProjectUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProjectOut:
    service = ProjectService(db)
    project, cnt = await service.update_project(
        project_id=project_id,
        user=user,
        updates=payload.model_dump(exclude_unset=True),
    )
    return ProjectOut.model_validate(project).model_copy(update={"document_count": cnt})


@router.delete("/projects/{project_id}", response_model=MessageResponse)
async def delete_project(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    service = ProjectService(db)
    await service.delete_project(project_id=project_id, user=user)
    return MessageResponse(message="Project deleted successfully.")
