"""Async Neo4j driver management and strictly parameterized graph lifecycle operations."""

from __future__ import annotations

import uuid
from typing import Any

from neo4j import AsyncDriver, AsyncGraphDatabase

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

_neo4j_driver: AsyncDriver | None = None


def get_neo4j_driver() -> AsyncDriver:
    global _neo4j_driver
    if _neo4j_driver is None:
        settings = get_settings()
        _neo4j_driver = AsyncGraphDatabase.driver(
            settings.neo4j_uri,
            auth=(settings.neo4j_user, settings.neo4j_password),
            max_connection_pool_size=25,
            connection_acquisition_timeout=15.0,
        )
    return _neo4j_driver


async def close_neo4j_driver() -> None:
    global _neo4j_driver
    if _neo4j_driver is not None:
        await _neo4j_driver.close()
        _neo4j_driver = None


async def check_neo4j_health() -> dict[str, Any]:
    settings = get_settings()
    try:
        driver = get_neo4j_driver()
        async with driver.session(database=settings.neo4j_database) as session:
            result = await session.run("RETURN 1 AS ok")
            record = await result.single()
            return {"status": "up" if record and record["ok"] == 1 else "down"}
    except Exception as exc:
        logger.warning("neo4j_health_check_failed", error=str(exc))
        return {"status": "down", "error": type(exc).__name__}


async def upsert_workspace_node(
    *, workspace_id: uuid.UUID, organization_id: uuid.UUID, name: str
) -> None:
    settings = get_settings()
    query = """
    MERGE (w:Workspace {workspace_id: $workspace_id})
    ON CREATE SET w.created_at = datetime()
    SET w.organization_id = $organization_id,
        w.name = $name,
        w.updated_at = datetime()
    """
    try:
        driver = get_neo4j_driver()
        async with driver.session(database=settings.neo4j_database) as session:
            await session.run(
                query,
                workspace_id=str(workspace_id),
                organization_id=str(organization_id),
                name=name,
            )
    except Exception as exc:
        logger.warning("neo4j_workspace_upsert_failed", workspace_id=str(workspace_id), error=str(exc))


async def upsert_project_node(
    *, project_id: uuid.UUID, workspace_id: uuid.UUID, name: str, code: str, status: str
) -> None:
    settings = get_settings()
    query = """
    MERGE (w:Workspace {workspace_id: $workspace_id})
    MERGE (p:Project {project_id: $project_id})
    ON CREATE SET p.created_at = datetime()
    SET p.workspace_id = $workspace_id,
        p.name = $name,
        p.code = $code,
        p.status = $status,
        p.updated_at = datetime()
    MERGE (w)-[:HAS_PROJECT]->(p)
    """
    try:
        driver = get_neo4j_driver()
        async with driver.session(database=settings.neo4j_database) as session:
            await session.run(
                query,
                workspace_id=str(workspace_id),
                project_id=str(project_id),
                name=name,
                code=code,
                status=status,
            )
    except Exception as exc:
        logger.warning("neo4j_project_upsert_failed", project_id=str(project_id), error=str(exc))


async def mark_document_deleted_in_graph(
    *, workspace_id: uuid.UUID, document_id: uuid.UUID
) -> dict[str, int]:
    """Deactivates deleted document nodes, chunks, and orphaned claims in Neo4j."""
    settings = get_settings()
    query = """
    MATCH (d:Document {document_id: $document_id, workspace_id: $workspace_id})
    SET d.is_deleted = true, d.deleted_at = datetime()
    WITH d
    OPTIONAL MATCH (d)-[:HAS_VERSION]->(dv:DocumentVersion)
    SET dv.is_current = false
    WITH d, dv
    OPTIONAL MATCH (dv)-[:HAS_CHUNK]->(c:Chunk)
    SET c.is_current = false
    WITH d, collect(DISTINCT c) AS chunks
    UNWIND (CASE WHEN size(chunks) = 0 THEN [null] ELSE chunks END) AS ch
    OPTIONAL MATCH (cl:Claim {workspace_id: $workspace_id})-[ev:SUPPORTED_BY]->(ch)
    DELETE ev
    WITH count(DISTINCT ch) AS deactivated_chunks, collect(DISTINCT cl) AS touched_claims
    UNWIND (CASE WHEN size(touched_claims) = 0 THEN [null] ELSE touched_claims END) AS claim
    OPTIONAL MATCH (claim)-[rem:SUPPORTED_BY]->(active_c:Chunk {is_current: true})
    WITH deactivated_chunks, claim, count(rem) AS remaining_ev
    FOREACH (_ IN CASE WHEN claim IS NOT NULL AND remaining_ev = 0 THEN [1] ELSE [] END |
        SET claim.is_active = false, claim.evidence_count = 0
    )
    FOREACH (_ IN CASE WHEN claim IS NOT NULL AND remaining_ev > 0 THEN [1] ELSE [] END |
        SET claim.evidence_count = remaining_ev
    )
    RETURN max(deactivated_chunks) AS deactivated_chunks
    """
    try:
        driver = get_neo4j_driver()
        async with driver.session(database=settings.neo4j_database) as session:
            result = await session.run(
                query,
                workspace_id=str(workspace_id),
                document_id=str(document_id),
            )
            record = await result.single()
            return {"deactivated_chunks": int(record["deactivated_chunks"]) if record else 0}
    except Exception as exc:
        logger.warning("neo4j_document_delete_failed", document_id=str(document_id), error=str(exc))
        return {"deactivated_chunks": 0}


async def get_workspace_graph_stats(*, workspace_id: uuid.UUID) -> dict[str, Any]:
    """Returns real entity, claim, and chunk counts for a workspace from Neo4j."""
    settings = get_settings()
    query = """
    OPTIONAL MATCH (e:Entity {workspace_id: $workspace_id, status: 'active'})
    WITH count(e) AS entities_count, collect(e.entity_type) AS entity_types
    OPTIONAL MATCH (cl:Claim {workspace_id: $workspace_id, is_active: true})
    WITH entities_count, entity_types, count(cl) AS claims_count
    OPTIONAL MATCH (c:Chunk {workspace_id: $workspace_id, is_current: true})
    RETURN entities_count, claims_count, count(c) AS chunks_count, entity_types
    """
    try:
        driver = get_neo4j_driver()
        async with driver.session(database=settings.neo4j_database) as session:
            result = await session.run(query, workspace_id=str(workspace_id))
            record = await result.single()
            if not record:
                return {
                    "entities_count": 0,
                    "claims_count": 0,
                    "chunks_count": 0,
                    "entity_distribution": {},
                }
            dist: dict[str, int] = {}
            for et in record["entity_types"] or []:
                if et:
                    dist[et] = dist.get(et, 0) + 1
            return {
                "entities_count": int(record["entities_count"]),
                "claims_count": int(record["claims_count"]),
                "chunks_count": int(record["chunks_count"]),
                "entity_distribution": dist,
            }
    except Exception as exc:
        logger.warning("neo4j_stats_failed", workspace_id=str(workspace_id), error=str(exc))
        return {
            "entities_count": 0,
            "claims_count": 0,
            "chunks_count": 0,
            "entity_distribution": {},
        }
