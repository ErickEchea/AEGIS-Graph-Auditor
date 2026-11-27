"""Asynchronous PDF Report request, listing, and isolated download service."""

from __future__ import annotations

import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError
from app.models.audit import Report
from app.models.documents import Project
from app.models.enums import ReportStatus, UserRole
from app.models.identity import User
from app.schemas.auditing import ReportCreateRequest
from app.security.storage import IsolatedFileStorage
from app.services.audit_service import AuditService
from app.services.workspace_service import WorkspaceService
from app.workers.tasks.report_tasks import generate_audit_report_pdf


class ReportService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.ws_service = WorkspaceService(db)
        self.audit = AuditService(db)
        self.storage = IsolatedFileStorage()

    async def request_report(
        self, *, request: ReportCreateRequest, user: User
    ) -> Report:
        await self.ws_service.assert_access(
            workspace_id=request.workspace_id, user=user, min_role=UserRole.ANALYST
        )
        if request.project_id is not None:
            proj = await self.db.get(Project, request.project_id)
            if proj is None or proj.workspace_id != request.workspace_id:
                raise NotFoundError("Project not found in this workspace.")

        report = Report(
            workspace_id=request.workspace_id,
            project_id=request.project_id,
            title=request.title.strip(),
            report_type=request.report_type,
            parameters_json={
                "query_run_ids": [str(qid) for qid in request.query_run_ids],
                "include_findings": request.include_findings,
                "include_timeline": request.include_timeline,
            },
            status=ReportStatus.QUEUED,
            generated_by=user.id,
        )
        self.db.add(report)
        await self.db.flush()

        await self.audit.record(
            action="reports.request",
            organization_id=user.organization_id,
            workspace_id=request.workspace_id,
            user_id=user.id,
            resource_type="report",
            resource_id=report.id,
            metadata={"report_type": request.report_type},
        )
        # Commit BEFORE Celery dispatch to prevent race conditions with worker session
        await self.db.commit()
        await self.db.refresh(report)

        generate_audit_report_pdf.delay(str(report.id))
        return report

    async def list_reports(
        self,
        *,
        workspace_id: uuid.UUID,
        user: User,
        project_id: uuid.UUID | None = None,
        limit: int = 50,
    ) -> list[Report]:
        await self.ws_service.assert_access(
            workspace_id=workspace_id, user=user, min_role=UserRole.VIEWER
        )
        stmt = select(Report).where(Report.workspace_id == workspace_id)
        if project_id is not None:
            stmt = stmt.where(Report.project_id == project_id)
        rows = (
            await self.db.execute(stmt.order_by(Report.created_at.desc()).limit(limit))
        ).scalars().all()
        return list(rows)

    async def get_report(self, *, report_id: uuid.UUID, user: User) -> Report:
        report = await self.db.get(Report, report_id)
        if report is None:
            raise NotFoundError("Report not found.")
        await self.ws_service.assert_access(
            workspace_id=report.workspace_id, user=user, min_role=UserRole.VIEWER
        )
        return report

    async def get_download_path(
        self, *, report_id: uuid.UUID, user: User
    ) -> tuple[Path, str]:
        report = await self.get_report(report_id=report_id, user=user)
        if report.status != ReportStatus.COMPLETED or not report.storage_key:
            raise ConflictError(
                f"Report is not ready for download (current status: {report.status.value})."
            )
        path = self.storage.get_file_path(report.storage_key)
        safe_title = "".join(
            ch if ch.isalnum() or ch in ("-", "_", " ") else "_" for ch in report.title
        ).strip().replace(" ", "_")[:60]
        filename = f"{safe_title or 'aegis_audit_report'}.pdf"
        return path, filename
