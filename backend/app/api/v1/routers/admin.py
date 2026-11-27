"""Administration, audit logs, system configuration, and real dashboard analytics endpoints."""

from __future__ import annotations

import math
import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.dependencies.auth import get_current_user, rate_limit_api
from app.core.database import get_db
from app.models.identity import User
from app.schemas.admin import (
    AdminUserCreate,
    AdminUserUpdate,
    AuditLogOut,
    DashboardMetricsOut,
    SystemSettingOut,
    SystemSettingUpdate,
)
from app.schemas.auth import UserOut
from app.schemas.common import PaginatedResponse
from app.services.admin_service import AdminService

router = APIRouter(tags=["Administration & Analytics"], dependencies=[Depends(rate_limit_api)])


@router.get("/admin/users", response_model=PaginatedResponse[UserOut])
async def list_org_users(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    search: str | None = Query(default=None, max_length=120),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[UserOut]:
    service = AdminService(db)
    rows, total = await service.list_users(actor=user, page=page, page_size=page_size, search=search)
    return PaginatedResponse(
        items=[UserOut.model_validate(u) for u in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=max(1, math.ceil(total / page_size)),
    )


@router.post("/admin/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def create_org_user(
    payload: AdminUserCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserOut:
    service = AdminService(db)
    created = await service.create_user(
        actor=user,
        email=payload.email,
        full_name=payload.full_name,
        password=payload.password,
        role=payload.role,
    )
    return UserOut.model_validate(created)


@router.patch("/admin/users/{target_user_id}", response_model=UserOut)
async def update_org_user(
    target_user_id: uuid.UUID,
    payload: AdminUserUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserOut:
    service = AdminService(db)
    updated = await service.update_user(
        actor=user,
        target_user_id=target_user_id,
        updates=payload.model_dump(exclude_unset=True),
    )
    return UserOut.model_validate(updated)


@router.get("/admin/audit-logs", response_model=PaginatedResponse[AuditLogOut])
async def list_audit_logs(
    workspace_id: uuid.UUID | None = Query(default=None),
    action: str | None = Query(default=None, max_length=120),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=30, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[AuditLogOut]:
    service = AdminService(db)
    rows, total = await service.list_audit_logs(
        actor=user,
        workspace_id=workspace_id,
        action=action,
        page=page,
        page_size=page_size,
    )
    return PaginatedResponse(
        items=[AuditLogOut.model_validate(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=max(1, math.ceil(total / page_size)),
    )


@router.get("/admin/settings", response_model=list[SystemSettingOut])
async def list_settings(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[SystemSettingOut]:
    service = AdminService(db)
    rows = await service.list_settings(actor=user)
    return [SystemSettingOut.model_validate(r) for r in rows]


@router.put("/admin/settings/{key}", response_model=SystemSettingOut)
async def upsert_setting(
    key: str,
    payload: SystemSettingUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SystemSettingOut:
    service = AdminService(db)
    row = await service.upsert_setting(actor=user, key=key, value=payload.value)
    return SystemSettingOut.model_validate(row)


@router.get("/analytics/workspaces/{workspace_id}/dashboard", response_model=DashboardMetricsOut)
async def get_dashboard_metrics(
    workspace_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DashboardMetricsOut:
    service = AdminService(db)
    return await service.get_dashboard_metrics(workspace_id=workspace_id, user=user)
