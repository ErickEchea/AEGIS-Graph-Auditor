"""Knowledge Graph Explorer, Entity Directory, Profile Inspector, and Relationships endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.dependencies.auth import get_current_user, rate_limit_api
from app.core.database import get_db
from app.graph.explorer_service import GraphExplorerService
from app.models.identity import User
from app.schemas.common import PaginatedResponse
from app.schemas.graph import (
    EntityProfileOut,
    EntitySummaryOut,
    RelationshipItemOut,
    SubgraphResponse,
)

router = APIRouter(tags=["Knowledge Graph"], dependencies=[Depends(rate_limit_api)])


@router.get("/graph/subgraph", response_model=SubgraphResponse)
async def get_subgraph(
    workspace_id: uuid.UUID = Query(...),
    project_id: uuid.UUID | None = Query(default=None),
    document_id: uuid.UUID | None = Query(default=None),
    entity_types: list[str] | None = Query(default=None),
    predicates: list[str] | None = Query(default=None),
    search: str | None = Query(default=None, max_length=160),
    center_entity_id: str | None = Query(default=None),
    limit_nodes: int = Query(default=80, ge=5, le=150),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SubgraphResponse:
    service = GraphExplorerService(db)
    return await service.get_subgraph(
        workspace_id=workspace_id,
        user=user,
        project_id=project_id,
        document_id=document_id,
        entity_types=entity_types,
        predicates=predicates,
        search=search,
        center_entity_id=center_entity_id,
        limit_nodes=limit_nodes,
    )


@router.get("/graph/entities/{entity_id}/expand", response_model=SubgraphResponse)
async def expand_entity_subgraph(
    entity_id: str,
    workspace_id: uuid.UUID = Query(...),
    limit: int = Query(default=40, ge=5, le=80),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SubgraphResponse:
    service = GraphExplorerService(db)
    return await service.expand_entity(
        workspace_id=workspace_id, entity_id=entity_id, user=user, limit=limit
    )


@router.get("/graph/paths", response_model=SubgraphResponse)
async def find_entity_paths(
    workspace_id: uuid.UUID = Query(...),
    source_entity_id: str = Query(...),
    target_entity_id: str = Query(...),
    max_hops: int = Query(default=3, ge=1, le=3),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SubgraphResponse:
    service = GraphExplorerService(db)
    return await service.find_paths(
        workspace_id=workspace_id,
        source_entity_id=source_entity_id,
        target_entity_id=target_entity_id,
        user=user,
        max_hops=max_hops,
    )


@router.get("/entities", response_model=PaginatedResponse[EntitySummaryOut])
async def list_entities(
    workspace_id: uuid.UUID = Query(...),
    entity_type: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=160),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[EntitySummaryOut]:
    service = GraphExplorerService(db)
    return await service.list_entities(
        workspace_id=workspace_id,
        user=user,
        entity_type=entity_type,
        search=search,
        page=page,
        page_size=page_size,
    )


@router.get("/entities/{entity_id}", response_model=EntityProfileOut)
async def get_entity_profile(
    entity_id: str,
    workspace_id: uuid.UUID = Query(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> EntityProfileOut:
    service = GraphExplorerService(db)
    return await service.get_entity_profile(
        workspace_id=workspace_id, entity_id=entity_id, user=user
    )


@router.get("/relationships", response_model=PaginatedResponse[RelationshipItemOut])
async def list_relationships(
    workspace_id: uuid.UUID = Query(...),
    predicate: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=160),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[RelationshipItemOut]:
    service = GraphExplorerService(db)
    return await service.list_relationships(
        workspace_id=workspace_id,
        user=user,
        predicate=predicate,
        search=search,
        page=page,
        page_size=page_size,
    )
