"""Organization, workspace, and workspace member RBAC schemas."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models.enums import UserRole


class WorkspaceCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=160)
    description: str | None = Field(default=None, max_length=1000)
    default_llm_model: str | None = Field(default=None, max_length=120)
    default_embedding_model: str | None = Field(default=None, max_length=120)
    default_embedding_dim: int | None = Field(default=None, ge=128, le=4096)
    chunk_size: int = Field(default=900, ge=200, le=4000)
    chunk_overlap: int = Field(default=150, ge=0, le=1000)


class WorkspaceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    description: str | None = Field(default=None, max_length=1000)
    default_llm_model: str | None = Field(default=None, max_length=120)
    default_embedding_model: str | None = Field(default=None, max_length=120)
    default_embedding_dim: int | None = Field(default=None, ge=128, le=4096)
    chunk_size: int | None = Field(default=None, ge=200, le=4000)
    chunk_overlap: int | None = Field(default=None, ge=0, le=1000)


class WorkspaceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    name: str
    slug: str
    description: str | None
    default_llm_model: str
    default_embedding_model: str
    default_embedding_dim: int
    chunk_size: int
    chunk_overlap: int
    my_role: UserRole | None = None
    created_at: datetime
    updated_at: datetime


class WorkspaceMemberAdd(BaseModel):
    email: EmailStr
    role: UserRole = UserRole.ANALYST


class WorkspaceMemberRoleUpdate(BaseModel):
    role: UserRole


class WorkspaceMemberOut(BaseModel):
    user_id: uuid.UUID
    email: EmailStr
    full_name: str
    role: UserRole
    joined_at: datetime
