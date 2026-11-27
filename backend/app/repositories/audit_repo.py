"""Audit logs, system settings, and real dashboard aggregation repository."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import Date, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import AuditLog, SystemSetting
from app.models.documents import Document, Project
from app.models.enums import PipelineStatus, ProjectStatus
from app.models.knowledge import QueryRun


class AuditRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def insert_audit_log(self, log: AuditLog) -> AuditLog:
        self.db.add(log)
        await self.db.flush()
        return log

    async def list_audit_logs(
        self,
        *,
        organization_id: uuid.UUID,
        workspace_id: uuid.UUID | None = None,
        action: str | None = None,
        page: int = 1,
        page_size: int = 30,
    ) -> tuple[list[AuditLog], int]:
        stmt = select(AuditLog).where(AuditLog.organization_id == organization_id)
        if workspace_id is not None:
            stmt = stmt.where(AuditLog.workspace_id == workspace_id)
        if action:
            stmt = stmt.where(AuditLog.action.ilike(f"%{action.strip()}%"))

        total = int((await self.db.execute(select(func.count()).select_from(stmt.subquery()))).scalar() or 0)
        rows = (
            await self.db.execute(
                stmt.order_by(AuditLog.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).scalars().all()
        return list(rows), total

    async def get_setting(self, scope: str, scope_id: uuid.UUID, key: str) -> SystemSetting | None:
        res = await self.db.execute(
            select(SystemSetting).where(
                SystemSetting.scope == scope,
                SystemSetting.scope_id == scope_id,
                SystemSetting.key == key,
            )
        )
        return res.scalar_one_or_none()

    async def list_settings(self, scope: str, scope_id: uuid.UUID) -> list[SystemSetting]:
        res = await self.db.execute(
            select(SystemSetting)
            .where(SystemSetting.scope == scope, SystemSetting.scope_id == scope_id)
            .order_by(SystemSetting.key.asc())
        )
        return list(res.scalars().all())

    async def upsert_setting(
        self,
        *,
        scope: str,
        scope_id: uuid.UUID,
        key: str,
        value_json: dict,
        updated_by: uuid.UUID | None,
    ) -> SystemSetting:
        existing = await self.get_setting(scope, scope_id, key)
        if existing:
            existing.value_json = value_json
            existing.updated_by = updated_by
            await self.db.flush()
            return existing
        setting = SystemSetting(
            scope=scope,
            scope_id=scope_id,
            key=key,
            value_json=value_json,
            updated_by=updated_by,
        )
        self.db.add(setting)
        await self.db.flush()
        return setting

    async def get_workspace_relational_metrics(self, workspace_id: uuid.UUID) -> dict:
        doc_rows = (
            await self.db.execute(
                select(Document.status, func.count(Document.id))
                .where(Document.workspace_id == workspace_id, Document.is_deleted.is_(False))
                .group_by(Document.status)
            )
        ).all()
        status_counts = {row[0]: int(row[1]) for row in doc_rows}
        processed = status_counts.get(PipelineStatus.COMPLETED, 0) + status_counts.get(
            PipelineStatus.PARTIAL, 0
        )
        failed = status_counts.get(PipelineStatus.FAILED, 0)
        total_docs = sum(status_counts.values())
        pending = total_docs - processed - failed - status_counts.get(PipelineStatus.CANCELLED, 0)

        active_projects = int(
            (
                await self.db.execute(
                    select(func.count(Project.id)).where(
                        Project.workspace_id == workspace_id,
                        Project.status == ProjectStatus.ACTIVE,
                    )
                )
            ).scalar()
            or 0
        )
        queries_executed = int(
            (
                await self.db.execute(
                    select(func.count(QueryRun.id)).where(QueryRun.workspace_id == workspace_id)
                )
            ).scalar()
            or 0
        )

        since = datetime.now(UTC) - timedelta(days=30)
        doc_day_col = cast(Document.created_at, Date)
        doc_series_rows = (
            await self.db.execute(
                select(doc_day_col.label("day"), func.count(Document.id))
                .where(
                    Document.workspace_id == workspace_id,
                    Document.is_deleted.is_(False),
                    Document.created_at >= since,
                )
                .group_by(doc_day_col)
                .order_by(doc_day_col.asc())
            )
        ).all()

        q_day_col = cast(QueryRun.created_at, Date)
        q_series_rows = (
            await self.db.execute(
                select(q_day_col.label("day"), func.count(QueryRun.id))
                .where(QueryRun.workspace_id == workspace_id, QueryRun.created_at >= since)
                .group_by(q_day_col)
                .order_by(q_day_col.asc())
            )
        ).all()

        recent_logs = (
            await self.db.execute(
                select(AuditLog)
                .where(AuditLog.workspace_id == workspace_id)
                .order_by(AuditLog.created_at.desc())
                .limit(15)
            )
        ).scalars().all()

        return {
            "documents_processed": processed,
            "documents_pending": max(pending, 0),
            "documents_failed": failed,
            "documents_total": total_docs,
            "active_projects": active_projects,
            "queries_executed": queries_executed,
            "document_growth_series": [
                {"date": str(r[0]), "count": int(r[1])} for r in doc_series_rows
            ],
            "query_activity_series": [
                {"date": str(r[0]), "count": int(r[1])} for r in q_series_rows
            ],
            "recent_activity": list(recent_logs),
        }
