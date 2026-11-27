"""Asynchronous PDF Audit Report generation, listing, status tracking, and secure download endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.dependencies.auth import get_current_user, rate_limit_api
from app.core.database import get_db
from app.models.identity import User
from app.reports.service import ReportService
from app.schemas.auditing import ReportCreateRequest, ReportOut

router = APIRouter(prefix="/reports", tags=["Audit Reports"], dependencies=[Depends(rate_limit_api)])


@router.post("", response_model=ReportOut, status_code=status.HTTP_202_ACCEPTED)
async def request_pdf_report(
    payload: ReportCreateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ReportOut:
    service = ReportService(db)
    report = await service.request_report(request=payload, user=user)
    return ReportOut.model_validate(report)


@router.get("", response_model=list[ReportOut])
async def list_reports(
    workspace_id: uuid.UUID = Query(...),
    project_id: uuid.UUID | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ReportOut]:
    service = ReportService(db)
    rows = await service.list_reports(
        workspace_id=workspace_id, user=user, project_id=project_id
    )
    return [ReportOut.model_validate(r) for r in rows]


@router.get("/{report_id}", response_model=ReportOut)
async def get_report(
    report_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ReportOut:
    service = ReportService(db)
    report = await service.get_report(report_id=report_id, user=user)
    return ReportOut.model_validate(report)


@router.get("/{report_id}/download")
async def download_report_pdf(
    report_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    service = ReportService(db)
    path, filename = await service.get_download_path(report_id=report_id, user=user)
    return FileResponse(path=path, filename=filename, media_type="application/pdf")
