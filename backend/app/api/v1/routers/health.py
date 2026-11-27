"""Liveness and readiness probes checking PostgreSQL, Neo4j, Redis, and Ollama."""

from __future__ import annotations

from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.core.database import check_postgres_health
from app.integrations.neo4j.client import check_neo4j_health
from app.integrations.ollama.health import check_ollama_health
from app.integrations.redis_client import check_redis_health
from app.schemas.common import HealthResponse

router = APIRouter(prefix="/health", tags=["Health"])


@router.get("/live", response_model=HealthResponse)
async def liveness() -> HealthResponse:
    settings = get_settings()
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        environment=settings.app_env,
        checks={"process": "up"},
    )


@router.get("/ready", response_model=HealthResponse)
async def readiness() -> JSONResponse:
    settings = get_settings()
    pg_ok = False
    try:
        pg_ok = await check_postgres_health()
    except Exception:
        pg_ok = False

    neo4j_res = await check_neo4j_health()
    redis_res = await check_redis_health()
    ollama_res = await check_ollama_health()

    core_healthy = (
        pg_ok and neo4j_res.get("status") == "up" and redis_res.get("status") == "up"
    )
    overall = "ok" if (core_healthy and ollama_res.get("status") == "up") else (
        "degraded" if core_healthy else "unhealthy"
    )
    payload = HealthResponse(
        status=overall,
        service=settings.app_name,
        environment=settings.app_env,
        checks={
            "postgres": {"status": "up" if pg_ok else "down"},
            "neo4j": neo4j_res,
            "redis": redis_res,
            "ollama": ollama_res,
        },
    )
    http_code = status.HTTP_200_OK if core_healthy else status.HTTP_503_SERVICE_UNAVAILABLE
    return JSONResponse(status_code=http_code, content=payload.model_dump())
