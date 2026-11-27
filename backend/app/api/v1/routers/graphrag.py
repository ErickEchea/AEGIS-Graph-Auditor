"""Hybrid GraphRAG query execution, session history, and dynamic query suggestions endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.dependencies.auth import get_current_user, rate_limit_api
from app.core.database import get_db
from app.graphrag.engine import GraphRAGEngine
from app.graphrag.schemas import (
    GraphRAGQueryRequest,
    GraphRAGQueryResponse,
    QueryRunSummaryOut,
    QuerySessionOut,
)
from app.models.identity import User

router = APIRouter(tags=["GraphRAG Intelligence"], dependencies=[Depends(rate_limit_api)])


@router.post("/graphrag/query", response_model=GraphRAGQueryResponse)
async def run_graphrag_query(
    payload: GraphRAGQueryRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> GraphRAGQueryResponse:
    engine = GraphRAGEngine(db)
    return await engine.execute_query(request=payload, user=user)


@router.get("/graphrag/suggestions", response_model=list[str])
async def get_query_suggestions(
    workspace_id: uuid.UUID = Query(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[str]:
    engine = GraphRAGEngine(db)
    return await engine.get_suggestions(workspace_id=workspace_id, user=user)


@router.get("/queries/sessions", response_model=list[QuerySessionOut])
async def list_query_sessions(
    workspace_id: uuid.UUID = Query(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[QuerySessionOut]:
    engine = GraphRAGEngine(db)
    return await engine.list_sessions(workspace_id=workspace_id, user=user)


@router.get("/queries/sessions/{session_id}", response_model=list[QueryRunSummaryOut])
async def get_query_session_runs(
    session_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[QueryRunSummaryOut]:
    engine = GraphRAGEngine(db)
    return await engine.get_session_runs(session_id=session_id, user=user)


@router.get("/queries/{query_run_id}", response_model=QueryRunSummaryOut)
async def get_query_run(
    query_run_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> QueryRunSummaryOut:
    engine = GraphRAGEngine(db)
    return await engine.get_query_run(query_run_id=query_run_id, user=user)
