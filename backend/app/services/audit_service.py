"""Structured security and operational audit logging service."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import correlation_id_ctx
from app.models.audit import AuditLog
from app.repositories.audit_repo import AuditRepository

_BLOCKED_METADATA_KEYS = {"password", "token", "secret", "cookie", "authorization", "raw_text"}


def _sanitize_metadata(metadata: dict[str, Any] | None) -> dict[str, Any]:
    if not metadata:
        return {}
    return {
        k: ("[REDACTED]" if any(b in k.lower() for b in _BLOCKED_METADATA_KEYS) else v)
        for k, v in metadata.items()
    }


class AuditService:
    def __init__(self, db: AsyncSession) -> None:
        self.repo = AuditRepository(db)

    async def record(
        self,
        *,
        action: str,
        outcome: str = "success",
        organization_id: uuid.UUID | None = None,
        workspace_id: uuid.UUID | None = None,
        user_id: uuid.UUID | None = None,
        resource_type: str | None = None,
        resource_id: str | uuid.UUID | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
        duration_ms: int | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> AuditLog:
        entry = AuditLog(
            correlation_id=correlation_id_ctx.get(),
            organization_id=organization_id,
            workspace_id=workspace_id,
            user_id=user_id,
            action=action,
            resource_type=resource_type,
            resource_id=str(resource_id) if resource_id is not None else None,
            outcome=outcome,
            ip_address=ip_address,
            user_agent=(user_agent or "")[:512] or None,
            duration_ms=duration_ms,
            metadata_json=_sanitize_metadata(metadata),
        )
        return await self.repo.insert_audit_log(entry)
