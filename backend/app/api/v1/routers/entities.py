"""Entity Resolution candidate review and merge history endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.dependencies.auth import get_current_user, rate_limit_api
from app.core.database import get_db
from app.models.enums import MergeCandidateStatus
from app.models.identity import User
from app.schemas.entities import EntityMergeCandidateOut, EntityMergeHistoryOut
from app.services.entity_resolution_service import EntityResolutionService

router = APIRouter(tags=["Entity Resolution"], dependencies=[Depends(rate_limit_api)])


@router.get(
    "/workspaces/{workspace_id}/entities/merge-candidates",
    response_model=list[EntityMergeCandidateOut],
)
async def list_merge_candidates(
    workspace_id: uuid.UUID,
    candidate_status: MergeCandidateStatus | None = Query(
        default=MergeCandidateStatus.PENDING, alias="status"
    ),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[EntityMergeCandidateOut]:
    service = EntityResolutionService(db)
    rows = await service.list_candidates(
        workspace_id=workspace_id, user=user, status=candidate_status
    )
    return [EntityMergeCandidateOut.model_validate(r) for r in rows]


@router.post(
    "/workspaces/{workspace_id}/entities/merge-candidates/{candidate_id}/approve",
    response_model=EntityMergeHistoryOut,
)
async def approve_merge_candidate(
    workspace_id: uuid.UUID,
    candidate_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> EntityMergeHistoryOut:
    service = EntityResolutionService(db)
    history = await service.approve_merge(
        workspace_id=workspace_id, candidate_id=candidate_id, user=user
    )
    return EntityMergeHistoryOut.model_validate(history)


@router.post(
    "/workspaces/{workspace_id}/entities/merge-candidates/{candidate_id}/reject",
    response_model=EntityMergeCandidateOut,
)
async def reject_merge_candidate(
    workspace_id: uuid.UUID,
    candidate_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> EntityMergeCandidateOut:
    service = EntityResolutionService(db)
    cand = await service.reject_merge(
        workspace_id=workspace_id, candidate_id=candidate_id, user=user
    )
    return EntityMergeCandidateOut.model_validate(cand)


@router.get(
    "/workspaces/{workspace_id}/entities/merge-history",
    response_model=list[EntityMergeHistoryOut],
)
async def list_merge_history(
    workspace_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[EntityMergeHistoryOut]:
    service = EntityResolutionService(db)
    rows = await service.list_history(workspace_id=workspace_id, user=user)
    return [EntityMergeHistoryOut.model_validate(r) for r in rows]
