"""Workspace-isolated Knowledge Graph Explorer, Entity Directory, and Inspector Service."""

from __future__ import annotations

import math
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import NotFoundError
from app.graph.cypher_catalog import ParameterizedCypherCatalog
from app.integrations.neo4j.client import get_neo4j_driver
from app.models.documents import Project
from app.models.enums import UserRole
from app.models.identity import User
from app.models.knowledge import EntityMergeHistory
from app.schemas.common import PaginatedResponse
from app.schemas.graph import (
    EntityDocumentRefOut,
    EntityProfileOut,
    EntitySummaryOut,
    EvidenceLinkOut,
    RelationshipItemOut,
    SubgraphEdge,
    SubgraphNode,
    SubgraphResponse,
)
from app.services.workspace_service import WorkspaceService


class GraphExplorerService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.ws_service = WorkspaceService(db)
        self.settings = get_settings()

    async def _allowed_project_ids(
        self, workspace_id: uuid.UUID, project_id: uuid.UUID | None = None
    ) -> list[str]:
        stmt = select(Project.id).where(Project.workspace_id == workspace_id)
        if project_id is not None:
            stmt = stmt.where(Project.id == project_id)
        rows = (await self.db.execute(stmt)).scalars().all()
        return [str(pid) for pid in rows]

    async def get_subgraph(
        self,
        *,
        workspace_id: uuid.UUID,
        user: User,
        project_id: uuid.UUID | None = None,
        document_id: uuid.UUID | None = None,
        entity_types: list[str] | None = None,
        predicates: list[str] | None = None,
        search: str | None = None,
        center_entity_id: str | None = None,
        limit_nodes: int = 80,
    ) -> SubgraphResponse:
        await self.ws_service.assert_access(
            workspace_id=workspace_id, user=user, min_role=UserRole.VIEWER
        )
        allowed_projects = await self._allowed_project_ids(workspace_id, project_id)
        if not allowed_projects:
            return SubgraphResponse(workspace_id=str(workspace_id))

        capped_nodes = min(max(limit_nodes, 5), 150)
        driver = get_neo4j_driver()
        ws_str = str(workspace_id)
        doc_str = str(document_id) if document_id else None
        search_low = search.strip().lower() if search and search.strip() else None
        etypes = [e.strip().upper() for e in (entity_types or []) if e.strip()]
        preds = [p.strip().upper() for p in (predicates or []) if p.strip()]

        nodes_map: dict[str, SubgraphNode] = {}
        edges_map: dict[str, SubgraphEdge] = {}

        async with driver.session(database=self.settings.neo4j_database) as session:
            # Query active verified claims within authorized workspace/project/document scope
            claim_query = """
            MATCH (cl:Claim {workspace_id: $ws_id, is_active: true})
            MATCH (cl)-[:SUBJECT]->(s:Entity {workspace_id: $ws_id, status: 'active'})
            MATCH (cl)-[:OBJECT]->(o:Entity {workspace_id: $ws_id, status: 'active'})
            MATCH (cl)-[ev:SUPPORTED_BY]->(c:Chunk {workspace_id: $ws_id, is_current: true})
            WHERE c.project_id IN $allowed_projects
              AND ($doc_id IS NULL OR c.document_id = $doc_id)
              AND (size($preds) = 0 OR cl.predicate IN $preds)
              AND (size($etypes) = 0 OR s.entity_type IN $etypes OR o.entity_type IN $etypes)
              AND ($center_id IS NULL OR s.entity_id = $center_id OR o.entity_id = $center_id)
              AND ($search IS NULL
                   OR toLower(s.canonical_name) CONTAINS $search
                   OR toLower(o.canonical_name) CONTAINS $search
                   OR toLower(cl.predicate) CONTAINS $search
                   OR toLower(coalesce(cl.clause_ref, '')) CONTAINS $search)
            WITH cl, s, o, collect(DISTINCT c.document_filename) AS docs, count(DISTINCT ev) AS ev_cnt
            RETURN cl.claim_id AS claim_id,
                   cl.predicate AS predicate,
                   cl.confidence AS confidence,
                   cl.summary_text AS summary_text,
                   cl.clause_ref AS clause_ref,
                   cl.amount_value AS amount_value,
                   cl.amount_currency AS amount_currency,
                   cl.effective_date AS effective_date,
                   ev_cnt,
                   docs,
                   s.entity_id AS s_id, s.canonical_name AS s_name, s.entity_type AS s_type,
                   coalesce(s.mention_count, 0) AS s_mentions, coalesce(s.document_count, 0) AS s_docs,
                   o.entity_id AS o_id, o.canonical_name AS o_name, o.entity_type AS o_type,
                   coalesce(o.mention_count, 0) AS o_mentions, coalesce(o.document_count, 0) AS o_docs
            ORDER BY ev_cnt DESC, cl.confidence DESC
            LIMIT $edge_limit
            """
            res = await session.run(
                claim_query,
                ws_id=ws_str,
                allowed_projects=allowed_projects,
                doc_id=doc_str,
                preds=preds,
                etypes=etypes,
                center_id=center_entity_id,
                search=search_low,
                edge_limit=capped_nodes * 2,
            )
            async for rec in res:
                if len(nodes_map) >= capped_nodes and (
                    rec["s_id"] not in nodes_map or rec["o_id"] not in nodes_map
                ):
                    continue
                for prefix in ("s", "o"):
                    eid = str(rec[f"{prefix}_id"])
                    if eid not in nodes_map:
                        nodes_map[eid] = SubgraphNode(
                            id=eid,
                            label=str(rec[f"{prefix}_name"]),
                            node_type="Entity",
                            entity_type=str(rec[f"{prefix}_type"]),
                            mention_count=int(rec[f"{prefix}_mentions"]),
                            document_count=int(rec[f"{prefix}_docs"]),
                            is_seed=(eid == center_entity_id),
                        )
                cid = str(rec["claim_id"])
                edges_map[cid] = SubgraphEdge(
                    id=cid,
                    source=str(rec["s_id"]),
                    target=str(rec["o_id"]),
                    label=str(rec["predicate"]),
                    claim_id=cid,
                    confidence=float(rec["confidence"] or 0.0),
                    evidence_count=int(rec["ev_cnt"] or 1),
                    supporting_documents=list(rec["docs"] or []),
                    properties={
                        "summary_text": rec["summary_text"] or "",
                        "clause_ref": rec["clause_ref"],
                        "amount_value": rec["amount_value"],
                        "amount_currency": rec["amount_currency"],
                        "effective_date": rec["effective_date"],
                    },
                )

            # Include isolated entities (if corpus has entities without claims yet) when room permits
            if len(nodes_map) < min(capped_nodes, 30) and not center_entity_id and not preds:
                ent_res = await session.run(
                    """
                    MATCH (c:Chunk {workspace_id: $ws_id, is_current: true})-[:MENTIONS]->(e:Entity {workspace_id: $ws_id, status: 'active'})
                    WHERE c.project_id IN $allowed_projects
                      AND ($doc_id IS NULL OR c.document_id = $doc_id)
                      AND (size($etypes) = 0 OR e.entity_type IN $etypes)
                      AND ($search IS NULL OR toLower(e.canonical_name) CONTAINS $search)
                    RETURN DISTINCT e.entity_id AS eid, e.canonical_name AS name,
                           e.entity_type AS etype, coalesce(e.mention_count, 0) AS mc,
                           coalesce(e.document_count, 0) AS dc
                    ORDER BY mc DESC
                    LIMIT $rem
                    """,
                    ws_id=ws_str,
                    allowed_projects=allowed_projects,
                    doc_id=doc_str,
                    etypes=etypes,
                    search=search_low,
                    rem=capped_nodes - len(nodes_map),
                )
                async for r in ent_res:
                    eid = str(r["eid"])
                    if eid not in nodes_map:
                        nodes_map[eid] = SubgraphNode(
                            id=eid,
                            label=str(r["name"]),
                            node_type="Entity",
                            entity_type=str(r["etype"]),
                            mention_count=int(r["mc"]),
                            document_count=int(r["dc"]),
                        )

        return SubgraphResponse(
            workspace_id=ws_str,
            nodes=list(nodes_map.values()),
            edges=list(edges_map.values()),
            truncated=len(nodes_map) >= capped_nodes,
            total_nodes=len(nodes_map),
            total_edges=len(edges_map),
        )

    async def expand_entity(
        self, *, workspace_id: uuid.UUID, entity_id: str, user: User, limit: int = 40
    ) -> SubgraphResponse:
        return await self.get_subgraph(
            workspace_id=workspace_id,
            user=user,
            center_entity_id=entity_id,
            limit_nodes=min(limit, 80),
        )

    async def find_paths(
        self,
        *,
        workspace_id: uuid.UUID,
        source_entity_id: str,
        target_entity_id: str,
        user: User,
        max_hops: int = 3,
    ) -> SubgraphResponse:
        await self.ws_service.assert_access(
            workspace_id=workspace_id, user=user, min_role=UserRole.VIEWER
        )
        allowed_projects = await self._allowed_project_ids(workspace_id)
        catalog = ParameterizedCypherCatalog(get_neo4j_driver(), self.settings.neo4j_database)
        rows = await catalog.find_claims_connecting_entities(
            workspace_id=str(workspace_id),
            allowed_project_ids=allowed_projects,
            source_entity_id=source_entity_id,
            target_entity_id=target_entity_id,
            max_hops=max_hops,
        )
        nodes: dict[str, SubgraphNode] = {}
        edges: dict[str, SubgraphEdge] = {}
        for r in rows:
            for side in ("subject", "object"):
                eid = str(r[f"{side}_id"])
                if eid not in nodes:
                    nodes[eid] = SubgraphNode(
                        id=eid,
                        label=str(r[f"{side}_name"]),
                        node_type="Entity",
                        entity_type=str(r[f"{side}_type"]),
                        is_seed=(eid in (source_entity_id, target_entity_id)),
                    )
            cid = str(r["claim_id"])
            if cid not in edges:
                edges[cid] = SubgraphEdge(
                    id=cid,
                    source=str(r["subject_id"]),
                    target=str(r["object_id"]),
                    label=str(r["predicate"]),
                    claim_id=cid,
                    confidence=float(r["confidence"] or 0.0),
                    evidence_count=1,
                    supporting_documents=[str(r["filename"])],
                    properties={"summary_text": r["summary_text"] or "", "quote": r["quote"] or ""},
                )
            else:
                edges[cid].evidence_count += 1
                if str(r["filename"]) not in edges[cid].supporting_documents:
                    edges[cid].supporting_documents.append(str(r["filename"]))

        return SubgraphResponse(
            workspace_id=str(workspace_id),
            nodes=list(nodes.values()),
            edges=list(edges.values()),
            total_nodes=len(nodes),
            total_edges=len(edges),
        )

    async def list_entities(
        self,
        *,
        workspace_id: uuid.UUID,
        user: User,
        entity_type: str | None = None,
        search: str | None = None,
        page: int = 1,
        page_size: int = 25,
    ) -> PaginatedResponse[EntitySummaryOut]:
        await self.ws_service.assert_access(
            workspace_id=workspace_id, user=user, min_role=UserRole.VIEWER
        )
        driver = get_neo4j_driver()
        ws_str = str(workspace_id)
        et = entity_type.strip().upper() if entity_type else None
        q = search.strip().lower() if search and search.strip() else None

        async with driver.session(database=self.settings.neo4j_database) as session:
            cnt_rec = await (
                await session.run(
                    """
                    MATCH (e:Entity {workspace_id: $ws_id, status: 'active'})
                    WHERE ($et IS NULL OR e.entity_type = $et)
                      AND ($q IS NULL OR toLower(e.canonical_name) CONTAINS $q OR toLower(coalesce(e.aliases_text, '')) CONTAINS $q)
                    RETURN count(e) AS total
                    """,
                    ws_id=ws_str,
                    et=et,
                    q=q,
                )
            ).single()
            total = int(cnt_rec["total"]) if cnt_rec else 0

            rows_res = await session.run(
                """
                MATCH (e:Entity {workspace_id: $ws_id, status: 'active'})
                WHERE ($et IS NULL OR e.entity_type = $et)
                  AND ($q IS NULL OR toLower(e.canonical_name) CONTAINS $q OR toLower(coalesce(e.aliases_text, '')) CONTAINS $q)
                RETURN e.entity_id AS entity_id,
                       e.canonical_name AS canonical_name,
                       e.normalized_name AS normalized_name,
                       e.entity_type AS entity_type,
                       coalesce(e.aliases, []) AS aliases,
                       coalesce(e.mention_count, 0) AS mention_count,
                       coalesce(e.document_count, 0) AS document_count
                ORDER BY mention_count DESC, canonical_name ASC
                SKIP $skip LIMIT $limit
                """,
                ws_id=ws_str,
                et=et,
                q=q,
                skip=(page - 1) * page_size,
                limit=page_size,
            )
            items = [EntitySummaryOut(**dict(r)) async for r in rows_res]

        return PaginatedResponse(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=max(1, math.ceil(total / page_size)),
        )

    async def get_entity_profile(
        self, *, workspace_id: uuid.UUID, entity_id: str, user: User
    ) -> EntityProfileOut:
        await self.ws_service.assert_access(
            workspace_id=workspace_id, user=user, min_role=UserRole.VIEWER
        )
        allowed_projects = await self._allowed_project_ids(workspace_id)
        driver = get_neo4j_driver()
        ws_str = str(workspace_id)

        async with driver.session(database=self.settings.neo4j_database) as session:
            base_rec = await (
                await session.run(
                    """
                    MATCH (e:Entity {entity_id: $eid, workspace_id: $ws_id})
                    RETURN e.entity_id AS entity_id,
                           e.canonical_name AS canonical_name,
                           e.normalized_name AS normalized_name,
                           e.entity_type AS entity_type,
                           coalesce(e.aliases, []) AS aliases,
                           coalesce(e.mention_count, 0) AS mention_count,
                           coalesce(e.document_count, 0) AS document_count
                    """,
                    eid=entity_id,
                    ws_id=ws_str,
                )
            ).single()
            if base_rec is None:
                raise NotFoundError("Entity not found in this workspace.")

            docs_res = await session.run(
                """
                MATCH (c:Chunk {workspace_id: $ws_id, is_current: true})-[:MENTIONS]->(e:Entity {entity_id: $eid, workspace_id: $ws_id})
                WHERE c.project_id IN $allowed_projects
                RETURN c.document_id AS document_id,
                       c.document_filename AS filename,
                       c.project_id AS project_id,
                       count(c) AS mention_count
                ORDER BY mention_count DESC
                """,
                ws_id=ws_str,
                eid=entity_id,
                allowed_projects=allowed_projects,
            )
            docs = [EntityDocumentRefOut(**dict(r)) async for r in docs_res]

            rels_res = await session.run(
                """
                MATCH (e:Entity {entity_id: $eid, workspace_id: $ws_id})
                MATCH (cl:Claim {workspace_id: $ws_id, is_active: true})-[:SUBJECT]->(s:Entity)
                MATCH (cl)-[:OBJECT]->(o:Entity)
                WHERE s.entity_id = $eid OR o.entity_id = $eid
                MATCH (cl)-[ev:SUPPORTED_BY]->(c:Chunk {workspace_id: $ws_id, is_current: true})
                WHERE c.project_id IN $allowed_projects
                RETURN cl.claim_id AS claim_id,
                       cl.predicate AS predicate,
                       s.entity_id AS subject_id, s.canonical_name AS subject_name, s.entity_type AS subject_type,
                       o.entity_id AS object_id, o.canonical_name AS object_name, o.entity_type AS object_type,
                       coalesce(cl.confidence, 0.0) AS confidence,
                       coalesce(cl.summary_text, '') AS summary_text,
                       cl.clause_ref AS clause_ref,
                       cl.effective_date AS effective_date,
                       cl.expiry_date AS expiry_date,
                       cl.amount_value AS amount_value,
                       cl.amount_currency AS amount_currency,
                       coalesce(cl.validation_status, 'unverified') AS validation_status,
                       collect({
                           evidence_id: ev.evidence_id,
                           chunk_id: c.chunk_id,
                           document_id: c.document_id,
                           document_version_id: c.document_version_id,
                           filename: c.document_filename,
                           page_start: c.page_start,
                           page_end: c.page_end,
                           char_start: coalesce(ev.char_start, c.char_start),
                           char_end: coalesce(ev.char_end, c.char_end),
                           quote: coalesce(ev.quote, '')
                       }) AS evidences
                ORDER BY confidence DESC
                LIMIT 80
                """,
                ws_id=ws_str,
                eid=entity_id,
                allowed_projects=allowed_projects,
            )
            outgoing: list[RelationshipItemOut] = []
            incoming: list[RelationshipItemOut] = []
            async for r in rels_res:
                evs = [EvidenceLinkOut(**ev) for ev in (r["evidences"] or []) if ev.get("evidence_id")]
                item = RelationshipItemOut(
                    claim_id=str(r["claim_id"]),
                    predicate=str(r["predicate"]),
                    subject_id=str(r["subject_id"]),
                    subject_name=str(r["subject_name"]),
                    subject_type=str(r["subject_type"]),
                    object_id=str(r["object_id"]),
                    object_name=str(r["object_name"]),
                    object_type=str(r["object_type"]),
                    confidence=float(r["confidence"]),
                    summary_text=str(r["summary_text"]),
                    clause_ref=r["clause_ref"],
                    effective_date=r["effective_date"],
                    expiry_date=r["expiry_date"],
                    amount_value=r["amount_value"],
                    amount_currency=r["amount_currency"],
                    validation_status=str(r["validation_status"]),
                    evidence_count=len(evs),
                    evidences=evs,
                )
                if item.subject_id == entity_id:
                    outgoing.append(item)
                else:
                    incoming.append(item)

        merge_rows = (
            await self.db.execute(
                select(EntityMergeHistory)
                .where(
                    EntityMergeHistory.workspace_id == workspace_id,
                    (EntityMergeHistory.target_entity_neo4j_id == entity_id)
                    | (EntityMergeHistory.source_entity_neo4j_id == entity_id),
                )
                .order_by(EntityMergeHistory.merged_at.desc())
                .limit(20)
            )
        ).scalars().all()
        merge_history: list[dict[str, Any]] = [
            {
                "id": str(m.id),
                "source_entity_id": m.source_entity_neo4j_id,
                "target_entity_id": m.target_entity_neo4j_id,
                "merge_mode": m.merge_mode,
                "merged_at": m.merged_at.isoformat(),
                "snapshot": m.source_snapshot_json,
            }
            for m in merge_rows
        ]

        return EntityProfileOut(
            entity_id=str(base_rec["entity_id"]),
            workspace_id=ws_str,
            canonical_name=str(base_rec["canonical_name"]),
            normalized_name=str(base_rec["normalized_name"]),
            entity_type=str(base_rec["entity_type"]),
            aliases=list(base_rec["aliases"] or []),
            mention_count=int(base_rec["mention_count"]),
            document_count=int(base_rec["document_count"]),
            documents=docs,
            outgoing_relationships=outgoing,
            incoming_relationships=incoming,
            merge_history=merge_history,
        )

    async def list_relationships(
        self,
        *,
        workspace_id: uuid.UUID,
        user: User,
        predicate: str | None = None,
        search: str | None = None,
        page: int = 1,
        page_size: int = 25,
    ) -> PaginatedResponse[RelationshipItemOut]:
        await self.ws_service.assert_access(
            workspace_id=workspace_id, user=user, min_role=UserRole.VIEWER
        )
        allowed_projects = await self._allowed_project_ids(workspace_id)
        if not allowed_projects:
            return PaginatedResponse(items=[], total=0, page=page, page_size=page_size, total_pages=1)

        driver = get_neo4j_driver()
        ws_str = str(workspace_id)
        pred = predicate.strip().upper() if predicate else None
        q = search.strip().lower() if search and search.strip() else None

        async with driver.session(database=self.settings.neo4j_database) as session:
            cnt_rec = await (
                await session.run(
                    """
                    MATCH (cl:Claim {workspace_id: $ws_id, is_active: true})-[:SUBJECT]->(s:Entity)
                    MATCH (cl)-[:OBJECT]->(o:Entity)
                    MATCH (cl)-[:SUPPORTED_BY]->(c:Chunk {workspace_id: $ws_id, is_current: true})
                    WHERE c.project_id IN $allowed_projects
                      AND ($pred IS NULL OR cl.predicate = $pred)
                      AND ($q IS NULL OR toLower(s.canonical_name) CONTAINS $q OR toLower(o.canonical_name) CONTAINS $q OR toLower(cl.predicate) CONTAINS $q)
                    RETURN count(DISTINCT cl) AS total
                    """,
                    ws_id=ws_str,
                    allowed_projects=allowed_projects,
                    pred=pred,
                    q=q,
                )
            ).single()
            total = int(cnt_rec["total"]) if cnt_rec else 0

            res = await session.run(
                """
                MATCH (cl:Claim {workspace_id: $ws_id, is_active: true})-[:SUBJECT]->(s:Entity)
                MATCH (cl)-[:OBJECT]->(o:Entity)
                MATCH (cl)-[ev:SUPPORTED_BY]->(c:Chunk {workspace_id: $ws_id, is_current: true})
                WHERE c.project_id IN $allowed_projects
                  AND ($pred IS NULL OR cl.predicate = $pred)
                  AND ($q IS NULL OR toLower(s.canonical_name) CONTAINS $q OR toLower(o.canonical_name) CONTAINS $q OR toLower(cl.predicate) CONTAINS $q)
                RETURN cl.claim_id AS claim_id,
                       cl.predicate AS predicate,
                       s.entity_id AS subject_id, s.canonical_name AS subject_name, s.entity_type AS subject_type,
                       o.entity_id AS object_id, o.canonical_name AS object_name, o.entity_type AS object_type,
                       coalesce(cl.confidence, 0.0) AS confidence,
                       coalesce(cl.summary_text, '') AS summary_text,
                       cl.clause_ref AS clause_ref,
                       cl.effective_date AS effective_date,
                       cl.expiry_date AS expiry_date,
                       cl.amount_value AS amount_value,
                       cl.amount_currency AS amount_currency,
                       coalesce(cl.validation_status, 'unverified') AS validation_status,
                       collect({
                           evidence_id: ev.evidence_id,
                           chunk_id: c.chunk_id,
                           document_id: c.document_id,
                           document_version_id: c.document_version_id,
                           filename: c.document_filename,
                           page_start: c.page_start,
                           page_end: c.page_end,
                           char_start: coalesce(ev.char_start, c.char_start),
                           char_end: coalesce(ev.char_end, c.char_end),
                           quote: coalesce(ev.quote, '')
                       }) AS evidences
                ORDER BY confidence DESC
                SKIP $skip LIMIT $limit
                """,
                ws_id=ws_str,
                allowed_projects=allowed_projects,
                pred=pred,
                q=q,
                skip=(page - 1) * page_size,
                limit=page_size,
            )
            items: list[RelationshipItemOut] = []
            async for r in res:
                evs = [EvidenceLinkOut(**ev) for ev in (r["evidences"] or []) if ev.get("evidence_id")]
                items.append(
                    RelationshipItemOut(
                        claim_id=str(r["claim_id"]),
                        predicate=str(r["predicate"]),
                        subject_id=str(r["subject_id"]),
                        subject_name=str(r["subject_name"]),
                        subject_type=str(r["subject_type"]),
                        object_id=str(r["object_id"]),
                        object_name=str(r["object_name"]),
                        object_type=str(r["object_type"]),
                        confidence=float(r["confidence"]),
                        summary_text=str(r["summary_text"]),
                        clause_ref=r["clause_ref"],
                        effective_date=r["effective_date"],
                        expiry_date=r["expiry_date"],
                        amount_value=r["amount_value"],
                        amount_currency=r["amount_currency"],
                        validation_status=str(r["validation_status"]),
                        evidence_count=len(evs),
                        evidences=evs,
                    )
                )

        return PaginatedResponse(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=max(1, math.ceil(total / page_size)),
        )
