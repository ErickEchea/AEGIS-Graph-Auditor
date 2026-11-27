"""Smart Auditing endpoints: Clause Comparison, Inconsistency Detection, Hidden Relationships, and Timeline."""

from __future__ import annotations

import math
import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.dependencies.auth import get_current_user, rate_limit_api
from app.auditing.service import AuditingService
from app.core.database import get_db
from app.models.enums import FindingSeverity, FindingStatus, FindingType
from app.models.identity import User
from app.schemas.auditing import (
    AuditFindingOut,
    AuditScanRequest,
    AuditScanResponse,
    ClauseComparisonRequest,
    ClauseComparisonResponse,
    FindingStatusUpdate,
    TimelineResponse,
)
from app.schemas.common import PaginatedResponse

router = APIRouter(prefix="/findings", tags=["Smart Auditing"], dependencies=[Depends(rate_limit_api)])


@router.get("", response_model=PaginatedResponse[AuditFindingOut])
async def list_findings(
    workspace_id: uuid.UUID = Query(...),
    project_id: uuid.UUID | None = Query(default=None),
    finding_type: FindingType | None = Query(default=None),
    severity: FindingSeverity | None = Query(default=None),
    finding_status: FindingStatus | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[AuditFindingOut]:
    service = AuditingService(db)
    rows, total = await service.list_findings(
        workspace_id=workspace_id,
        user=user,
        project_id=project_id,
        finding_type=finding_type,
        severity=severity,
        status=finding_status,
        page=page,
        page_size=page_size,
    )
    return PaginatedResponse(
        items=[AuditFindingOut.model_validate(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=max(1, math.ceil(total / page_size)),
    )


@router.patch("/{finding_id}", response_model=AuditFindingOut)
async def update_finding_status(
    finding_id: uuid.UUID,
    payload: FindingStatusUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AuditFindingOut:
    service = AuditingService(db)
    row = await service.update_finding_status(
        finding_id=finding_id, status=payload.status, user=user
    )
    return AuditFindingOut.model_validate(row)


@router.post("/compare-clauses", response_model=ClauseComparisonResponse)
async def compare_clauses(
    payload: ClauseComparisonRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ClauseComparisonResponse:
    service = AuditingService(db)
    return await service.compare_clauses(request=payload, user=user)


@router.post("/detect-inconsistencies", response_model=AuditScanResponse)
async def detect_inconsistencies(
    payload: AuditScanRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AuditScanResponse:
    service = AuditingService(db)
    return await service.detect_inconsistencies(request=payload, user=user)


@router.post("/detect-hidden-relationships", response_model=AuditScanResponse)
async def detect_hidden_relationships(
    payload: AuditScanRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AuditScanResponse:
    service = AuditingService(db)
    return await service.detect_hidden_relationships(request=payload, user=user)


@router.get("/timeline", response_model=TimelineResponse)
async def get_timeline(
    workspace_id: uuid.UUID = Query(...),
    project_id: uuid.UUID | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TimelineResponse:
    service = AuditingService(db)
    return await service.get_timeline(
        workspace_id=workspace_id, project_id=project_id, user=user
    )
