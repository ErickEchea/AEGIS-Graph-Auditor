"""Master API v1 router aggregator."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.routers import (
    admin,
    auth,
    documents,
    entities,
    findings,
    graph,
    graphrag,
    health,
    ingestion,
    projects,
    reports,
    workspaces,
)

api_v1_router = APIRouter()
api_v1_router.include_router(health.router)
api_v1_router.include_router(auth.router)
api_v1_router.include_router(workspaces.router)
api_v1_router.include_router(projects.router)
api_v1_router.include_router(documents.router)
api_v1_router.include_router(ingestion.router)
api_v1_router.include_router(entities.router)
api_v1_router.include_router(graph.router)
api_v1_router.include_router(graphrag.router)
api_v1_router.include_router(findings.router)
api_v1_router.include_router(reports.router)
api_v1_router.include_router(admin.router)
