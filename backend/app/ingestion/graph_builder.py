"""Transactional idempotent Neo4j Knowledge Graph builder and Phase 9 integrity validator."""

from __future__ import annotations

import hashlib
import uuid
from typing import Any

from neo4j import Driver, GraphDatabase

from app.core.config import get_settings
from app.core.logging import get_logger
from app.ingestion.entity_resolution import ExistingGraphEntity
from app.ingestion.schemas import (
    DocumentChunk,
    GraphValidationReport,
    ResolvedEntity,
    VerifiedClaim,
    VerifiedMention,
)
from app.integrations.neo4j.index_manager import ensure_vector_indexes_sync

logger = get_logger(__name__)

_CLAIM_NS = uuid.UUID("c1a1b2e0-8d3f-44b1-b71d-7e9f1b9012aa")
_EVIDENCE_NS = uuid.UUID("e71d9c22-4a2b-47cd-a63e-52f8c7a041bb")


def compute_qualifiers_hash(
    *,
    subject_id: str,
    predicate: str,
    object_id: str,
    effective_date: str | None,
    expiry_date: str | None,
    amount_value: float | None,
    amount_currency: str | None,
    clause_ref: str | None,
) -> str:
    """Groups corroborating evidence for identical claims while separating contradictory values."""
    parts = [
        subject_id,
        predicate,
        object_id,
        (effective_date or "").strip().lower(),
        (expiry_date or "").strip().lower(),
        f"{amount_value:.4f}" if amount_value is not None else "",
        (amount_currency or "").strip().upper(),
        (clause_ref or "").strip().lower(),
    ]
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:32]


class KnowledgeGraphBuilder:
    def __init__(self, driver: Driver | None = None) -> None:
        settings = get_settings()
        self._owns_driver = driver is None
        self.database = settings.neo4j_database
        self.driver = driver or GraphDatabase.driver(
            settings.neo4j_uri,
            auth=(settings.neo4j_user, settings.neo4j_password),
        )

    def close(self) -> None:
        if self._owns_driver:
            self.driver.close()

    def fetch_reusable_embeddings(
        self, *, workspace_id: str, text_hashes: list[str], embedding_model: str
    ) -> dict[str, list[float]]:
        """Reuses vectors for unchanged chunks so re-uploads avoid redundant Ollama calls."""
        if not text_hashes:
            return {}
        query = """
        MATCH (c:Chunk)
        WHERE c.workspace_id = $workspace_id
          AND c.text_hash IN $text_hashes
          AND c.embedding_model = $embedding_model
          AND c.embedding IS NOT NULL
        RETURN c.text_hash AS text_hash, c.embedding AS embedding
        """
        reused: dict[str, list[float]] = {}
        with self.driver.session(database=self.database) as session:
            for rec in session.run(
                query,
                workspace_id=workspace_id,
                text_hashes=list(set(text_hashes)),
                embedding_model=embedding_model,
            ):
                if rec["embedding"]:
                    reused[str(rec["text_hash"])] = list(rec["embedding"])
        return reused

    def fetch_workspace_entities(self, *, workspace_id: str) -> list[ExistingGraphEntity]:
        query = """
        MATCH (e:Entity {workspace_id: $workspace_id, status: 'active'})
        RETURN e.entity_id AS entity_id,
               e.canonical_name AS canonical_name,
               e.normalized_name AS normalized_name,
               e.entity_type AS entity_type,
               coalesce(e.aliases, []) AS aliases,
               e.name_embedding AS name_embedding
        LIMIT 5000
        """
        entities: list[ExistingGraphEntity] = []
        with self.driver.session(database=self.database) as session:
            for rec in session.run(query, workspace_id=workspace_id):
                entities.append(
                    ExistingGraphEntity(
                        entity_id=str(rec["entity_id"]),
                        canonical_name=str(rec["canonical_name"]),
                        normalized_name=str(rec["normalized_name"]),
                        entity_type=str(rec["entity_type"]),
                        aliases=list(rec["aliases"] or []),
                        name_embedding=list(rec["name_embedding"]) if rec["name_embedding"] else None,
                    )
                )
        return entities

    def write_document_graph(
        self,
        *,
        organization_id: str,
        workspace_id: str,
        workspace_name: str,
        project_id: str,
        project_name: str,
        project_code: str,
        document_id: str,
        document_filename: str,
        classification: str,
        version_id: str,
        version_number: int,
        sha256_hash: str,
        page_count: int,
        extraction_model: str,
        embedding_model: str,
        embedding_model_version: str,
        embedding_dim: int,
        chunks: list[DocumentChunk],
        mentions: list[VerifiedMention],
        claims: list[VerifiedClaim],
        entity_map: dict[tuple[str, str], ResolvedEntity],
    ) -> dict[str, int]:
        ensure_vector_indexes_sync(
            self.driver,
            database=self.database,
            model_name=embedding_model,
            dimensions=embedding_dim,
        )

        # Deduplicate resolved entities for upsert
        unique_entities: dict[str, ResolvedEntity] = {}
        for ent in entity_map.values():
            unique_entities[ent.entity_id] = ent

        chunk_rows = [
            {
                "chunk_id": c.chunk_id,
                "workspace_id": workspace_id,
                "project_id": project_id,
                "document_id": document_id,
                "document_version_id": version_id,
                "document_filename": document_filename,
                "chunk_index": c.chunk_index,
                "page_start": c.page_start,
                "page_end": c.page_end,
                "char_start": c.char_start,
                "char_end": c.char_end,
                "section_title": c.section_title,
                "section_type": c.section_type,
                "text": c.text,
                "text_hash": c.text_hash,
                "embedding": c.embedding,
                "embedding_model": c.embedding_model or embedding_model,
                "embedding_model_version": c.embedding_model_version or embedding_model_version,
                "embedding_dim": c.embedding_dim or embedding_dim,
            }
            for c in chunks
        ]

        entity_rows = [
            {
                "entity_id": ent.entity_id,
                "workspace_id": workspace_id,
                "canonical_name": ent.canonical_name,
                "normalized_name": ent.normalized_name,
                "entity_type": ent.entity_type.value,
                "aliases": ent.aliases,
                "aliases_text": " | ".join(ent.aliases),
                "name_embedding": ent.name_embedding,
                "embedding_model": embedding_model,
            }
            for ent in unique_entities.values()
        ]

        mention_rows: list[dict[str, Any]] = []
        for m in mentions:
            ent = entity_map.get((m.surface_form.strip().lower(), m.entity_type.value))
            if ent is None:
                continue
            mention_rows.append(
                {
                    "chunk_id": m.chunk_id,
                    "entity_id": ent.entity_id,
                    "surface_form": m.surface_form,
                    "char_start": m.char_start,
                    "char_end": m.char_end,
                    "confidence": m.confidence,
                    "document_id": document_id,
                    "version_id": version_id,
                }
            )

        claim_rows: list[dict[str, Any]] = []
        touched_claim_ids: set[str] = set()
        for cl in claims:
            subj = entity_map.get((cl.subject_surface.strip().lower(), cl.subject_type.value))
            obj = entity_map.get((cl.object_surface.strip().lower(), cl.object_type.value))
            if subj is None or obj is None or subj.entity_id == obj.entity_id:
                continue
            q_hash = compute_qualifiers_hash(
                subject_id=subj.entity_id,
                predicate=cl.predicate,
                object_id=obj.entity_id,
                effective_date=cl.effective_date,
                expiry_date=cl.expiry_date,
                amount_value=cl.amount_value,
                amount_currency=cl.amount_currency,
                clause_ref=cl.clause_ref,
            )
            claim_id = str(uuid.uuid5(_CLAIM_NS, f"{workspace_id}:{q_hash}"))
            evidence_id = str(uuid.uuid5(_EVIDENCE_NS, f"{claim_id}:{cl.chunk_id}:{cl.char_start}"))
            touched_claim_ids.add(claim_id)
            claim_rows.append(
                {
                    "claim_id": claim_id,
                    "workspace_id": workspace_id,
                    "project_id": project_id,
                    "predicate": cl.predicate,
                    "qualifiers_hash": q_hash,
                    "confidence": cl.confidence,
                    "extraction_method": "llm_structured_v1",
                    "extraction_model": extraction_model,
                    "summary_text": cl.summary_text,
                    "clause_ref": cl.clause_ref,
                    "effective_date": cl.effective_date,
                    "expiry_date": cl.expiry_date,
                    "amount_value": cl.amount_value,
                    "amount_currency": cl.amount_currency,
                    "subject_id": subj.entity_id,
                    "object_id": obj.entity_id,
                    "chunk_id": cl.chunk_id,
                    "evidence_id": evidence_id,
                    "quote": cl.quote,
                    "page_start": cl.page_start,
                    "page_end": cl.page_end,
                    "char_start": cl.char_start,
                    "char_end": cl.char_end,
                    "verified_alignment": cl.verified_alignment,
                    "document_id": document_id,
                    "version_id": version_id,
                }
            )

        with self.driver.session(database=self.database) as session:
            # 1. Upsert Document hierarchy
            session.run(
                """
                MERGE (w:Workspace {workspace_id: $workspace_id})
                ON CREATE SET w.created_at = datetime()
                SET w.organization_id = $organization_id, w.name = $workspace_name, w.updated_at = datetime()
                MERGE (p:Project {project_id: $project_id})
                ON CREATE SET p.created_at = datetime()
                SET p.workspace_id = $workspace_id, p.name = $project_name, p.code = $project_code, p.updated_at = datetime()
                MERGE (w)-[:HAS_PROJECT]->(p)
                MERGE (d:Document {document_id: $document_id})
                ON CREATE SET d.created_at = datetime()
                SET d.workspace_id = $workspace_id,
                    d.project_id = $project_id,
                    d.original_filename = $document_filename,
                    d.classification = $classification,
                    d.is_deleted = false,
                    d.updated_at = datetime()
                MERGE (p)-[:HAS_DOCUMENT]->(d)
                MERGE (dv:DocumentVersion {version_id: $version_id})
                ON CREATE SET dv.created_at = datetime()
                SET dv.document_id = $document_id,
                    dv.workspace_id = $workspace_id,
                    dv.project_id = $project_id,
                    dv.version_number = $version_number,
                    dv.sha256_hash = $sha256_hash,
                    dv.is_current = true,
                    dv.page_count = $page_count,
                    dv.extraction_model = $extraction_model,
                    dv.embedding_model = $embedding_model,
                    dv.embedding_model_version = $embedding_model_version,
                    dv.embedding_dim = $embedding_dim,
                    dv.updated_at = datetime()
                MERGE (d)-[:HAS_VERSION]->(dv)
                """,
                organization_id=organization_id,
                workspace_id=workspace_id,
                workspace_name=workspace_name,
                project_id=project_id,
                project_name=project_name,
                project_code=project_code,
                document_id=document_id,
                document_filename=document_filename,
                classification=classification,
                version_id=version_id,
                version_number=version_number,
                sha256_hash=sha256_hash,
                page_count=page_count,
                extraction_model=extraction_model,
                embedding_model=embedding_model,
                embedding_model_version=embedding_model_version,
                embedding_dim=embedding_dim,
            )

            # 2. Upsert Chunks and NEXT_CHUNK chain
            if chunk_rows:
                session.run(
                    """
                    MATCH (dv:DocumentVersion {version_id: $version_id})
                    UNWIND $chunks AS row
                    MERGE (c:Chunk {chunk_id: row.chunk_id})
                    ON CREATE SET c.created_at = datetime()
                    SET c.workspace_id = row.workspace_id,
                        c.project_id = row.project_id,
                        c.document_id = row.document_id,
                        c.document_version_id = row.document_version_id,
                        c.document_filename = row.document_filename,
                        c.chunk_index = row.chunk_index,
                        c.page_start = row.page_start,
                        c.page_end = row.page_end,
                        c.char_start = row.char_start,
                        c.char_end = row.char_end,
                        c.section_title = row.section_title,
                        c.section_type = row.section_type,
                        c.text = row.text,
                        c.text_hash = row.text_hash,
                        c.is_current = true,
                        c.embedding = row.embedding,
                        c.embedding_model = row.embedding_model,
                        c.embedding_model_version = row.embedding_model_version,
                        c.embedding_dim = row.embedding_dim
                    MERGE (dv)-[:HAS_CHUNK]->(c)
                    """,
                    version_id=version_id,
                    chunks=chunk_rows,
                )
                session.run(
                    """
                    MATCH (dv:DocumentVersion {version_id: $version_id})-[:HAS_CHUNK]->(c:Chunk)
                    WITH c ORDER BY c.chunk_index ASC
                    WITH collect(c) AS ordered
                    UNWIND range(0, size(ordered) - 2) AS i
                    WITH ordered[i] AS c1, ordered[i + 1] AS c2
                    MERGE (c1)-[:NEXT_CHUNK]->(c2)
                    """,
                    version_id=version_id,
                )

            # 3. Upsert Entities
            if entity_rows:
                session.run(
                    """
                    UNWIND $entities AS row
                    MERGE (e:Entity {entity_id: row.entity_id})
                    ON CREATE SET e.created_at = datetime(),
                                  e.status = 'active',
                                  e.canonical_name = row.canonical_name
                    SET e.workspace_id = row.workspace_id,
                        e.normalized_name = row.normalized_name,
                        e.entity_type = row.entity_type,
                        e.aliases = row.aliases,
                        e.aliases_text = row.aliases_text,
                        e.embedding_model = row.embedding_model,
                        e.updated_at = datetime()
                    FOREACH (_ IN CASE WHEN row.name_embedding IS NOT NULL THEN [1] ELSE [] END |
                        SET e.name_embedding = row.name_embedding
                    )
                    """,
                    entities=entity_rows,
                )

            # 4. Upsert MENTIONS edges
            if mention_rows:
                session.run(
                    """
                    UNWIND $mentions AS row
                    MATCH (c:Chunk {chunk_id: row.chunk_id, workspace_id: $workspace_id})
                    MATCH (e:Entity {entity_id: row.entity_id, workspace_id: $workspace_id})
                    MERGE (c)-[r:MENTIONS {surface_form: row.surface_form, char_start: row.char_start}]->(e)
                    SET r.char_end = row.char_end,
                        r.confidence = row.confidence,
                        r.document_id = row.document_id,
                        r.version_id = row.version_id
                    """,
                    workspace_id=workspace_id,
                    mentions=mention_rows,
                )

            # 5. Upsert reified Claims + SUBJECT + OBJECT + SUPPORTED_BY
            if claim_rows:
                session.run(
                    """
                    UNWIND $claims AS row
                    MATCH (s:Entity {entity_id: row.subject_id, workspace_id: $workspace_id})
                    MATCH (o:Entity {entity_id: row.object_id, workspace_id: $workspace_id})
                    MATCH (c:Chunk {chunk_id: row.chunk_id, workspace_id: $workspace_id})
                    MERGE (cl:Claim {claim_id: row.claim_id})
                    ON CREATE SET cl.extracted_at = datetime(),
                                  cl.validation_status = 'unverified'
                    SET cl.workspace_id = row.workspace_id,
                        cl.project_id = row.project_id,
                        cl.predicate = row.predicate,
                        cl.qualifiers_hash = row.qualifiers_hash,
                        cl.confidence = CASE
                            WHEN cl.confidence IS NULL OR row.confidence > cl.confidence THEN row.confidence
                            ELSE cl.confidence END,
                        cl.extraction_method = row.extraction_method,
                        cl.extraction_model = row.extraction_model,
                        cl.summary_text = row.summary_text,
                        cl.clause_ref = row.clause_ref,
                        cl.effective_date = row.effective_date,
                        cl.expiry_date = row.expiry_date,
                        cl.amount_value = row.amount_value,
                        cl.amount_currency = row.amount_currency,
                        cl.is_active = true,
                        cl.updated_at = datetime()
                    MERGE (cl)-[:SUBJECT]->(s)
                    MERGE (cl)-[:OBJECT]->(o)
                    MERGE (cl)-[ev:SUPPORTED_BY {evidence_id: row.evidence_id}]->(c)
                    SET ev.quote = row.quote,
                        ev.page_start = row.page_start,
                        ev.page_end = row.page_end,
                        ev.char_start = row.char_start,
                        ev.char_end = row.char_end,
                        ev.verified_alignment = row.verified_alignment,
                        ev.document_id = row.document_id,
                        ev.version_id = row.version_id,
                        ev.chunk_id = row.chunk_id
                    """,
                    workspace_id=workspace_id,
                    claims=claim_rows,
                )

            # 6. Deactivate previous versions of the SAME document cleanly after new version writes
            session.run(
                """
                MATCH (d:Document {document_id: $document_id, workspace_id: $workspace_id})-[:HAS_VERSION]->(old_dv:DocumentVersion)
                WHERE old_dv.version_id <> $version_id
                SET old_dv.is_current = false
                WITH old_dv
                OPTIONAL MATCH (old_dv)-[:HAS_CHUNK]->(old_c:Chunk)
                SET old_c.is_current = false
                """,
                workspace_id=workspace_id,
                document_id=document_id,
                version_id=version_id,
            )

            # 7. Refresh entity mention/document counts and claim evidence counts
            if entity_rows:
                session.run(
                    """
                    UNWIND $eids AS eid
                    MATCH (e:Entity {entity_id: eid, workspace_id: $workspace_id})
                    OPTIONAL MATCH (c:Chunk {workspace_id: $workspace_id, is_current: true})-[:MENTIONS]->(e)
                    WITH e, count(c) AS m_cnt, count(DISTINCT c.document_id) AS d_cnt
                    SET e.mention_count = m_cnt, e.document_count = d_cnt
                    """,
                    workspace_id=workspace_id,
                    eids=list(unique_entities.keys()),
                )

            if touched_claim_ids:
                session.run(
                    """
                    UNWIND $cids AS cid
                    MATCH (cl:Claim {claim_id: cid, workspace_id: $workspace_id})
                    OPTIONAL MATCH (cl)-[ev:SUPPORTED_BY]->(c:Chunk {is_current: true})
                    WITH cl, count(ev) AS ev_cnt
                    SET cl.evidence_count = ev_cnt, cl.is_active = (ev_cnt > 0)
                    """,
                    workspace_id=workspace_id,
                    cids=list(touched_claim_ids),
                )

        return {
            "chunks_written": len(chunk_rows),
            "entities_written": len(entity_rows),
            "claims_written": len(touched_claim_ids),
        }

    def validate_version_graph(
        self,
        *,
        workspace_id: str,
        version_id: str,
        expected_chunks: int,
        expected_dim: int,
    ) -> GraphValidationReport:
        """Stage 9: Referential integrity, workspace isolation, page & embedding validation."""
        issues: list[str] = []
        with self.driver.session(database=self.database) as session:
            c_rec = session.run(
                """
                MATCH (dv:DocumentVersion {version_id: $version_id})-[:HAS_CHUNK]->(c:Chunk)
                RETURN count(c) AS total_chunks,
                       sum(CASE WHEN c.workspace_id <> $workspace_id THEN 1 ELSE 0 END) AS bad_ws,
                       sum(CASE WHEN c.page_start IS NULL OR c.page_start < 1 THEN 1 ELSE 0 END) AS bad_pages,
                       sum(CASE WHEN c.embedding IS NULL OR size(c.embedding) <> $dim THEN 1 ELSE 0 END) AS bad_emb
                """,
                version_id=version_id,
                workspace_id=workspace_id,
                dim=expected_dim,
            ).single()

            total_chunks = int(c_rec["total_chunks"]) if c_rec else 0
            if total_chunks != expected_chunks:
                issues.append(f"Chunk count mismatch: expected {expected_chunks}, found {total_chunks}.")
            if c_rec and int(c_rec["bad_ws"]) > 0:
                issues.append(f"Workspace isolation violation on {c_rec['bad_ws']} chunks.")
            if c_rec and int(c_rec["bad_pages"]) > 0:
                issues.append(f"Invalid page references on {c_rec['bad_pages']} chunks.")
            if c_rec and int(c_rec["bad_emb"]) > 0:
                issues.append(f"Missing or wrong-dimension embeddings on {c_rec['bad_emb']} chunks.")

            cl_rec = session.run(
                """
                MATCH (dv:DocumentVersion {version_id: $version_id})-[:HAS_CHUNK]->(c:Chunk)<-[:SUPPORTED_BY]-(cl:Claim)
                WITH DISTINCT cl
                OPTIONAL MATCH (cl)-[:SUBJECT]->(s:Entity)
                OPTIONAL MATCH (cl)-[:OBJECT]->(o:Entity)
                RETURN count(cl) AS claims_cnt,
                       sum(CASE WHEN s IS NULL OR o IS NULL THEN 1 ELSE 0 END) AS orphan_claims,
                       sum(CASE WHEN cl.workspace_id <> $workspace_id THEN 1 ELSE 0 END) AS bad_cl_ws
                """,
                version_id=version_id,
                workspace_id=workspace_id,
            ).single()
            claims_cnt = int(cl_rec["claims_cnt"]) if cl_rec else 0
            if cl_rec and int(cl_rec["orphan_claims"]) > 0:
                issues.append(f"Found {cl_rec['orphan_claims']} claims missing SUBJECT or OBJECT.")
            if cl_rec and int(cl_rec["bad_cl_ws"]) > 0:
                issues.append(f"Workspace mismatch on {cl_rec['bad_cl_ws']} claims.")

            ent_rec = session.run(
                """
                MATCH (dv:DocumentVersion {version_id: $version_id})-[:HAS_CHUNK]->(c:Chunk)-[:MENTIONS]->(e:Entity)
                RETURN count(DISTINCT e) AS ent_cnt
                """,
                version_id=version_id,
            ).single()
            ent_cnt = int(ent_rec["ent_cnt"]) if ent_rec else 0

        return GraphValidationReport(
            valid=len(issues) == 0,
            chunks_verified=total_chunks,
            entities_verified=ent_cnt,
            claims_verified=claims_cnt,
            issues=issues,
        )
