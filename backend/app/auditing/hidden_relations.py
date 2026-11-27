"""Hidden Cross-Document Relationship Detector over Neo4j Knowledge Graph.

Discovers pairs of entities appearing in DIFFERENT documents that are linked indirectly
through a shared bridge entity (e.g., two suppliers bound to the same Project or Clause
across separate contracts/reports), always backed by verified multi-document evidences.
"""

from __future__ import annotations

from typing import Any

from neo4j import AsyncDriver

from app.auditing.inconsistency_detector import DetectedFindingDraft
from app.models.enums import FindingSeverity, FindingType


async def discover_hidden_cross_document_relations(
    *,
    driver: AsyncDriver,
    database: str,
    workspace_id: str,
    allowed_project_ids: list[str],
    active_document_ids: set[str],
    limit: int = 25,
) -> list[DetectedFindingDraft]:
    if not allowed_project_ids or not active_document_ids:
        return []

    query = """
    MATCH (e1:Entity {workspace_id: $ws_id, status: 'active'})
          <-[:SUBJECT|OBJECT]-(cl1:Claim {workspace_id: $ws_id, is_active: true})
          -[:SUBJECT|OBJECT]->(bridge:Entity {workspace_id: $ws_id, status: 'active'})
    WHERE e1.entity_id <> bridge.entity_id
      AND e1.entity_type IN ['SUPPLIER', 'COMPANY', 'CLIENT', 'PERSON', 'ORGANIZATION', 'CONTRACT']
    MATCH (bridge)<-[:SUBJECT|OBJECT]-(cl2:Claim {workspace_id: $ws_id, is_active: true})
          -[:SUBJECT|OBJECT]->(e2:Entity {workspace_id: $ws_id, status: 'active'})
    WHERE e2.entity_id <> bridge.entity_id
      AND e1.entity_id < e2.entity_id
      AND cl1.claim_id <> cl2.claim_id
      AND e2.entity_type IN ['SUPPLIER', 'COMPANY', 'CLIENT', 'PERSON', 'ORGANIZATION', 'CONTRACT']
    MATCH (cl1)-[ev1:SUPPORTED_BY]->(c1:Chunk {workspace_id: $ws_id, is_current: true})
    MATCH (cl2)-[ev2:SUPPORTED_BY]->(c2:Chunk {workspace_id: $ws_id, is_current: true})
    WHERE c1.project_id IN $project_ids
      AND c2.project_id IN $project_ids
      AND c1.document_id <> c2.document_id
      AND NOT EXISTS {
          MATCH (e1)<-[:SUBJECT|OBJECT]-(direct:Claim {workspace_id: $ws_id, is_active: true})
                -[:SUBJECT|OBJECT]->(e2)
      }
    RETURN DISTINCT
           e1.entity_id AS e1_id,
           e1.canonical_name AS e1_name,
           e1.entity_type AS e1_type,
           e2.entity_id AS e2_id,
           e2.canonical_name AS e2_name,
           e2.entity_type AS e2_type,
           bridge.entity_id AS bridge_id,
           bridge.canonical_name AS bridge_name,
           bridge.entity_type AS bridge_type,
           cl1.claim_id AS cl1_id,
           cl1.predicate AS cl1_pred,
           cl1.confidence AS cl1_conf,
           ev1.quote AS quote1,
           c1.chunk_id AS chunk1_id,
           c1.document_id AS doc1_id,
           c1.document_version_id AS ver1_id,
           c1.document_filename AS file1,
           c1.page_start AS page1,
           cl2.claim_id AS cl2_id,
           cl2.predicate AS cl2_pred,
           cl2.confidence AS cl2_conf,
           ev2.quote AS quote2,
           c2.chunk_id AS chunk2_id,
           c2.document_id AS doc2_id,
           c2.document_version_id AS ver2_id,
           c2.document_filename AS file2,
           c2.page_start AS page2
    ORDER BY (coalesce(cl1.confidence, 0.7) + coalesce(cl2.confidence, 0.7)) DESC
    LIMIT $limit
    """

    rows: list[dict[str, Any]] = []
    async with driver.session(database=database) as session:
        res = await session.run(
            query,
            ws_id=workspace_id,
            project_ids=allowed_project_ids,
            limit=limit * 2,
        )
        rows = [dict(r) async for r in res]

    drafts: list[DetectedFindingDraft] = []
    seen_pairs: set[tuple[str, str, str]] = set()
    for r in rows:
        if str(r["doc1_id"]) not in active_document_ids or str(r["doc2_id"]) not in active_document_ids:
            continue
        pair_key = (str(r["e1_id"]), str(r["e2_id"]), str(r["bridge_id"]))
        if pair_key in seen_pairs:
            continue
        seen_pairs.add(pair_key)

        conf = round(min(float(r.get("cl1_conf") or 0.8), float(r.get("cl2_conf") or 0.8)), 3)
        drafts.append(
            DetectedFindingDraft(
                finding_type=FindingType.HIDDEN_RELATIONSHIP,
                severity=FindingSeverity.MEDIUM,
                title=f"Conexión indirecta entre {r['e1_name']} y {r['e2_name']} vía {r['bridge_name']}",
                summary=(
                    f"«{r['e1_name']}» ({r['e1_type']}) y «{r['e2_name']}» ({r['e2_type']}) no aparecen "
                    f"vinculados directamente, pero convergen a través de «{r['bridge_name']}» ({r['bridge_type']}) "
                    f"en documentos distintos: {r['file1']} (pág. {r['page1']}) y {r['file2']} (pág. {r['page2']})."
                ),
                confidence_score=conf,
                analysis_json={
                    "entity_a": {"id": r["e1_id"], "name": r["e1_name"], "type": r["e1_type"]},
                    "bridge": {"id": r["bridge_id"], "name": r["bridge_name"], "type": r["bridge_type"]},
                    "entity_b": {"id": r["e2_id"], "name": r["e2_name"], "type": r["e2_type"]},
                    "path": [
                        f"{r['e1_name']} -[{r['cl1_pred']}]-> {r['bridge_name']}",
                        f"{r['bridge_name']} <-[{r['cl2_pred']}]- {r['e2_name']}",
                    ],
                },
                evidences_json=[
                    {
                        "document_id": str(r["doc1_id"]),
                        "document_version_id": str(r["ver1_id"]),
                        "filename": str(r["file1"]),
                        "page_start": int(r["page1"] or 1),
                        "page_end": int(r["page1"] or 1),
                        "chunk_id": str(r["chunk1_id"]),
                        "claim_id": str(r["cl1_id"]),
                        "quote": str(r["quote1"] or "")[:450],
                        "side": "A",
                    },
                    {
                        "document_id": str(r["doc2_id"]),
                        "document_version_id": str(r["ver2_id"]),
                        "filename": str(r["file2"]),
                        "page_start": int(r["page2"] or 1),
                        "page_end": int(r["page2"] or 1),
                        "chunk_id": str(r["chunk2_id"]),
                        "claim_id": str(r["cl2_id"]),
                        "quote": str(r["quote2"] or "")[:450],
                        "side": "B",
                    },
                ],
            )
        )
        if len(drafts) >= limit:
            break

    return drafts
