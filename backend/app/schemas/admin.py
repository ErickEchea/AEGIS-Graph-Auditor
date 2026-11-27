"""Administration, audit trail, system settings, and real dashboard KPI schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models.enums import UserRole


class AdminUserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(..., min_length=2, max_length=160)
    password: str = Field(..., min_length=10, max_length=128)
    role: UserRole = UserRole.ANALYST


class AdminUserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=160)
    role: UserRole | None = None
    is_active: bool | None = None


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    correlation_id: str
    organization_id: uuid.UUID | None
    workspace_id: uuid.UUID | None
    user_id: uuid.UUID | None
    action: str
    resource_type: str | None
    resource_id: str | None
    outcome: str
    ip_address: str | None
    duration_ms: int | None
    metadata_json: dict[str, Any]
    created_at: datetime


class SystemSettingUpdate(BaseModel):
    value: dict[str, Any]


class SystemSettingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    scope: str
    scope_id: uuid.UUID
    key: str
    value_json: dict[str, Any]
    updated_at: datetime


class TimeSeriesPoint(BaseModel):
    date: str
    count: int


class DashboardMetricsOut(BaseModel):
    workspace_id: uuid.UUID
    documents_processed: int
    documents_pending: int
    documents_failed: int
    documents_total: int
    active_projects: int
    queries_executed: int
    entities_identified: int
    relationships_discovered: int
    chunks_indexed: int
    entity_distribution: dict[str, int]
    document_growth_series: list[TimeSeriesPoint]
    query_activity_series: list[TimeSeriesPoint]
    recent_activity: list[AuditLogOut]
