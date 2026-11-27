"""Smart Auditing Service orchestrating Neo4j queries, deterministic detectors, PostgreSQL persistence, and RBAC."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auditing.clause_comparator import compare_document_chunks
from app.auditing.hidden_relations import discover_hidden_cross_document_relations
from app.auditing.inconsistency_detector import (
    DetectedFindingDraft,
    detect_inconsistencies_from_records,
)
from app.auditing.timeline_analyzer import build_timeline_from_graph
from app.core.config import get_settings
from app.core.exceptions import NotFoundError, ValidationError
from app.integrations.neo4j.client import get_neo4j_driver
from app.models.audit import AuditFinding
from app.models.documents import Document, Project
from app.models.enums import FindingSeverity, FindingStatus, FindingType, UserRole
from app.models.identity import User
from app.schemas.auditing import (
    ANALYTICAL_SIGNAL_DISCLAIMER,
    AuditFindingOut,
    AuditScanRequest,
    AuditScanResponse,
    ClauseComparisonRequest,
    ClauseComparisonResponse,
    TimelineResponse,
)
from app.services.audit_service import AuditService
from app.services.workspace_service import WorkspaceService


class AuditingService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.ws_service = WorkspaceService(db)
        self.audit = AuditService(db)
        self.settings = get_settings()

    async def _resolve_scope(
        self, *, workspace_id: uuid.UUID, project_id: uuid.UUID | None
    ) -> tuple[list[str], set[str]]:
        proj_stmt = select(Project.id).where(Project.workspace_id == workspace_id)
        if project_id is not None:
            proj_stmt = proj_stmt.where(Project.id == project_id)
        project_ids = [str(pid) for pid in (await self.db.execute(proj_stmt)).scalars().all()]
        if project_id is not None and not project_ids:
            raise NotFoundError("Project not found in this workspace.")

        doc_stmt = select(Document.id).where(
            Document.workspace_id == workspace_id,
            Document.is_deleted.is_(False),
        )
        if project_id is not None:
            doc_stmt = doc_stmt.where(Document.project_id == project_id)
        active_doc_ids = {str(did) for did in (await self.db.execute(doc_stmt)).scalars().all()}
        return project_ids, active_doc_ids

    async def _persist_drafts(
        self,
        *,
        workspace_id: uuid.UUID,
        project_id: uuid.UUID | None,
        user_id: uuid.UUID,
        drafts: list[DetectedFindingDraft],
    ) -> list[AuditFinding]:
        persisted: list[AuditFinding] = []
        if not drafts:
            return persisted

        existing_titles = set(
            (
                await self.db.execute(
                    select(AuditFinding.title).where(
                        AuditFinding.workspace_id == workspace_id,
                        AuditFinding.status != FindingStatus.DISMISSED,
                    )
                )
            ).scalars().all()
        )

        for d in drafts:
            if d.title in existing_titles:
                # Fetch existing active finding instead of duplicating
                existing = (
                    await self.db.execute(
                        select(AuditFinding)
                        .where(
                            AuditFinding.workspace_id == workspace_id,
                            AuditFinding.title == d.title,
                        )
                        .order_by(AuditFinding.created_at.desc())
                        .limit(1)
                    )
                ).scalar_one_or_none()
                if existing:
                    persisted.append(existing)
                continue

            row = AuditFinding(
                workspace_id=workspace_id,
                project_id=project_id,
                finding_type=d.finding_type,
                severity=d.severity,
                title=d.title[:240],
                summary=d.summary,
                analysis_json=d.analysis_json,
                evidences_json=d.evidences_json,
                confidence_score=d.confidence_score,
                status=FindingStatus.OPEN,
                created_by=user_id,
            )
            self.db.add(row)
            await self.db.flush()
            existing_titles.add(row.title)
            persisted.append(row)

        return persisted

    async def compare_clauses(
        self, *, request: ClauseComparisonRequest, user: User
    ) -> ClauseComparisonResponse:
        await self.ws_service.assert_access(
            workspace_id=request.workspace_id, user=user, min_role=UserRole.VIEWER
        )
        if request.document_a_id == request.document_b_id:
            raise ValidationError("Select two different documents to compare clauses.")

        docs = (
            await self.db.execute(
                select(Document).where(
                    Document.id.in_([request.document_a_id, request.document_b_id]),
                    Document.workspace_id == request.workspace_id,
                    Document.is_deleted.is_(False),
                )
            )
        ).scalars().all()
        doc_map = {d.id: d for d in docs}
        doc_a = doc_map.get(request.document_a_id)
        doc_b = doc_map.get(request.document_b_id)
        if doc_a is None or doc_b is None:
            raise NotFoundError("One or both documents were not found in this workspace.")

        driver = get_neo4j_driver()
        chunk_query = """
        MATCH (c:Chunk {workspace_id: $ws_id, document_id: $doc_id, is_current: true})
        RETURN c.chunk_id AS chunk_id,
               c.chunk_index AS chunk_index,
               c.page_start AS page_start,
               c.page_end AS page_end,
               c.section_title AS section_title,
               c.section_type AS section_type,
               c.text AS text,
               c.embedding AS embedding
        ORDER BY c.chunk_index ASC
        LIMIT 120
        """
        async with driver.session(database=self.settings.neo4j_database) as session:
            ra = await session.run(
                chunk_query, ws_id=str(request.workspace_id), doc_id=str(doc_a.id)
            )
            chunks_a = [dict(r) async for r in ra]
            rb = await session.run(
                chunk_query, ws_id=str(request.workspace_id), doc_id=str(doc_b.id)
            )
            chunks_b = [dict(r) async for r in rb]

        matches = compare_document_chunks(
            chunks_a=chunks_a,
            chunks_b=chunks_b,
            min_similarity=request.min_similarity,
        )

        persisted_ids: list[uuid.UUID] = []
        if request.persist_findings and matches:
            drafts = [
                DetectedFindingDraft(
                    finding_type=FindingType.CLAUSE_SIMILARITY,
                    severity=FindingSeverity.INFO if m.combined_score >= 0.72 else FindingSeverity.LOW,
                    title=(
                        f"Similitud analítica de cláusulas: {doc_a.original_filename} "
                        f"(p.{m.clause_a_page}) ↔ {doc_b.original_filename} (p.{m.clause_b_page})"
                    ),
                    summary=(
                        f"Señal analítica ({round(m.combined_score * 100)}%) entre «{m.clause_a_title}» "
                        f"y «{m.clause_b_title}». Señales compartidas: {', '.join(m.shared_signals) or 'contexto semántico'}. "
                        f"Diferencias: {'; '.join(m.textual_differences[:2])}."
                    ),
                    confidence_score=m.combined_score,
                    analysis_json={
                        "semantic_similarity": m.semantic_similarity,
                        "lexical_similarity": m.lexical_similarity,
                        "combined_score": m.combined_score,
                        "shared_signals": m.shared_signals,
                        "textual_differences": m.textual_differences,
                        "disclaimer": ANALYTICAL_SIGNAL_DISCLAIMER,
                    },
                    evidences_json=[
                        {
                            "document_id": str(doc_a.id),
                            "document_version_id": str(doc_a.current_version_id or ""),
                            "filename": doc_a.original_filename,
                            "page_start": m.clause_a_page,
                            "page_end": m.clause_a_page,
                            "chunk_id": m.chunk_a_id,
                            "quote": m.clause_a_excerpt,
                            "side": "A",
                        },
                        {
                            "document_id": str(doc_b.id),
                            "document_version_id": str(doc_b.current_version_id or ""),
                            "filename": doc_b.original_filename,
                            "page_start": m.clause_b_page,
                            "page_end": m.clause_b_page,
                            "chunk_id": m.chunk_b_id,
                            "quote": m.clause_b_excerpt,
                            "side": "B",
                        },
                    ],
                )
                for m in matches[:5]
            ]
            rows = await self._persist_drafts(
                workspace_id=request.workspace_id,
                project_id=doc_a.project_id if doc_a.project_id == doc_b.project_id else None,
                user_id=user.id,
                drafts=drafts,
            )
            persisted_ids = [r.id for r in rows]

        await self.audit.record(
            action="auditing.compare_clauses",
            organization_id=user.organization_id,
            workspace_id=request.workspace_id,
            user_id=user.id,
            resource_type="document",
            resource_id=doc_a.id,
            metadata={
                "document_a_id": str(doc_a.id),
                "document_b_id": str(doc_b.id),
                "matches_count": len(matches),
                "persisted": len(persisted_ids),
            },
        )

        return ClauseComparisonResponse(
            workspace_id=request.workspace_id,
            document_a_id=doc_a.id,
            document_a_filename=doc_a.original_filename,
            document_b_id=doc_b.id,
            document_b_filename=doc_b.original_filename,
            total_clauses_a=len(chunks_a),
            total_clauses_b=len(chunks_b),
            matches=matches,
            persisted_finding_ids=persisted_ids,
        )

    async def detect_inconsistencies(
        self, *, request: AuditScanRequest, user: User
    ) -> AuditScanResponse:
        await self.ws_service.assert_access(
            workspace_id=request.workspace_id, user=user, min_role=UserRole.ANALYST
        )
        project_ids, active_doc_ids = await self._resolve_scope(
            workspace_id=request.workspace_id, project_id=request.project_id
        )
        if not project_ids or not active_doc_ids:
            return AuditScanResponse(
                workspace_id=request.workspace_id,
                project_id=request.project_id,
                scan_type="inconsistencies",
                total_detected=0,
            )

        driver = get_neo4j_driver()
        ws_str = str(request.workspace_id)
        claims_q = """
        MATCH (cl:Claim {workspace_id: $ws_id, is_active: true})
        MATCH (cl)-[:SUBJECT]->(subj:Entity {workspace_id: $ws_id, status: 'active'})
        MATCH (cl)-[:OBJECT]->(obj:Entity {workspace_id: $ws_id, status: 'active'})
        MATCH (cl)-[ev:SUPPORTED_BY]->(c:Chunk {workspace_id: $ws_id, is_current: true})
        WHERE c.project_id IN $project_ids
        RETURN cl.claim_id AS claim_id,
               cl.predicate AS predicate,
               cl.confidence AS confidence,
               cl.amount_value AS amount_value,
               cl.amount_currency AS amount_currency,
               cl.effective_date AS effective_date,
               cl.expiry_date AS expiry_date,
               subj.entity_id AS subject_id,
               subj.canonical_name AS subject_name,
               obj.entity_id AS object_id,
               obj.canonical_name AS object_name,
               ev.quote AS quote,
               c.chunk_id AS chunk_id,
               c.document_id AS document_id,
               c.document_version_id AS document_version_id,
               c.document_filename AS filename,
               c.page_start AS page_start,
               c.page_end AS page_end
        LIMIT 500
        """
        chunks_q = """
        MATCH (c:Chunk {workspace_id: $ws_id, is_current: true})-[:MENTIONS]->(e:Entity {workspace_id: $ws_id, status: 'active'})
        WHERE c.project_id IN $project_ids
        RETURN DISTINCT
               e.entity_id AS entity_id,
               e.canonical_name AS entity_name,
               e.entity_type AS entity_type,
               c.chunk_id AS chunk_id,
               c.document_id AS document_id,
               c.document_version_id AS document_version_id,
               c.document_filename AS filename,
               c.page_start AS page_start,
               c.page_end AS page_end,
               c.text AS text
        LIMIT 600
        """
        async with driver.session(database=self.settings.neo4j_database) as session:
            cr = await session.run(claims_q, ws_id=ws_str, project_ids=project_ids)
            claims = [dict(r) async for r in cr if str(r["document_id"]) in active_doc_ids]
            er = await session.run(chunks_q, ws_id=ws_str, project_ids=project_ids)
            ent_chunks = [dict(r) async for r in er if str(r["document_id"]) in active_doc_ids]

        drafts = detect_inconsistencies_from_records(claims=claims, entity_chunks=ent_chunks)
        findings_out: list[AuditFindingOut] = []
        if request.persist_findings:
            rows = await self._persist_drafts(
                workspace_id=request.workspace_id,
                project_id=request.project_id,
                user_id=user.id,
                drafts=drafts,
            )
            findings_out = [AuditFindingOut.model_validate(r) for r in rows]
        else:
            now = datetime.now(UTC)
            findings_out = [
                AuditFindingOut(
                    id=uuid.uuid4(),
                    workspace_id=request.workspace_id,
                    project_id=request.project_id,
                    finding_type=d.finding_type,
                    severity=d.severity,
                    title=d.title,
                    summary=d.summary,
                    analysis_json=d.analysis_json,
                    evidences_json=d.evidences_json,
                    confidence_score=d.confidence_score,
                    status=FindingStatus.OPEN,
                    created_by=user.id,
                    reviewed_by=None,
                    created_at=now,
                    updated_at=now,
                )
                for d in drafts
            ]

        await self.audit.record(
            action="auditing.detect_inconsistencies",
            organization_id=user.organization_id,
            workspace_id=request.workspace_id,
            user_id=user.id,
            resource_type="workspace",
            resource_id=request.workspace_id,
            metadata={"detected_count": len(findings_out)},
        )

        return AuditScanResponse(
            workspace_id=request.workspace_id,
            project_id=request.project_id,
            scan_type="inconsistencies",
            total_detected=len(findings_out),
            findings=findings_out,
        )

    async def detect_hidden_relationships(
        self, *, request: AuditScanRequest, user: User
    ) -> AuditScanResponse:
        await self.ws_service.assert_access(
            workspace_id=request.workspace_id, user=user, min_role=UserRole.ANALYST
        )
        project_ids, active_doc_ids = await self._resolve_scope(
            workspace_id=request.workspace_id, project_id=request.project_id
        )
        drafts = await discover_hidden_cross_document_relations(
            driver=get_neo4j_driver(),
            database=self.settings.neo4j_database,
            workspace_id=str(request.workspace_id),
            allowed_project_ids=project_ids,
            active_document_ids=active_doc_ids,
        )

        findings_out: list[AuditFindingOut] = []
        if request.persist_findings:
            rows = await self._persist_drafts(
                workspace_id=request.workspace_id,
                project_id=request.project_id,
                user_id=user.id,
                drafts=drafts,
            )
            findings_out = [AuditFindingOut.model_validate(r) for r in rows]
        else:
            now = datetime.now(UTC)
            findings_out = [
                AuditFindingOut(
                    id=uuid.uuid4(),
                    workspace_id=request.workspace_id,
                    project_id=request.project_id,
                    finding_type=d.finding_type,
                    severity=d.severity,
                    title=d.title,
                    summary=d.summary,
                    analysis_json=d.analysis_json,
                    evidences_json=d.evidences_json,
                    confidence_score=d.confidence_score,
                    status=FindingStatus.OPEN,
                    created_by=user.id,
                    reviewed_by=None,
                    created_at=now,
                    updated_at=now,
                )
                for d in drafts
            ]

        await self.audit.record(
            action="auditing.detect_hidden_relationships",
            organization_id=user.organization_id,
            workspace_id=request.workspace_id,
            user_id=user.id,
            resource_type="workspace",
            resource_id=request.workspace_id,
            metadata={"detected_count": len(findings_out)},
        )

        return AuditScanResponse(
            workspace_id=request.workspace_id,
            project_id=request.project_id,
            scan_type="hidden_relationships",
            total_detected=len(findings_out),
            findings=findings_out,
        )

    async def get_timeline(
        self,
        *,
        workspace_id: uuid.UUID,
        project_id: uuid.UUID | None,
        user: User,
    ) -> TimelineResponse:
        await self.ws_service.assert_access(
            workspace_id=workspace_id, user=user, min_role=UserRole.VIEWER
        )
        project_ids, active_doc_ids = await self._resolve_scope(
            workspace_id=workspace_id, project_id=project_id
        )
        if not project_ids or not active_doc_ids:
            return TimelineResponse(workspace_id=workspace_id, project_id=project_id, total_events=0)

        driver = get_neo4j_driver()
        ws_str = str(workspace_id)
        claims_q = """
        MATCH (cl:Claim {workspace_id: $ws_id, is_active: true})
        WHERE cl.effective_date IS NOT NULL OR cl.expiry_date IS NOT NULL
        MATCH (cl)-[:SUBJECT]->(subj:Entity)
        MATCH (cl)-[:OBJECT]->(obj:Entity)
        MATCH (cl)-[ev:SUPPORTED_BY]->(c:Chunk {workspace_id: $ws_id, is_current: true})
        WHERE c.project_id IN $project_ids
        RETURN cl.claim_id AS claim_id,
               cl.predicate AS predicate,
               cl.summary_text AS summary_text,
               cl.effective_date AS effective_date,
               cl.expiry_date AS expiry_date,
               subj.canonical_name AS subject_name,
               obj.canonical_name AS object_name,
               ev.quote AS quote,
               c.document_id AS document_id,
               c.document_version_id AS document_version_id,
               c.document_filename AS filename,
               c.page_start AS page_start
        LIMIT 250
        """
        chunks_q = """
        MATCH (c:Chunk {workspace_id: $ws_id, is_current: true})
        WHERE c.project_id IN $project_ids
        OPTIONAL MATCH (c)-[:MENTIONS]->(e:Entity {workspace_id: $ws_id, status: 'active'})
        RETURN c.chunk_id AS chunk_id,
               c.document_id AS document_id,
               c.document_version_id AS document_version_id,
               c.document_filename AS filename,
               c.page_start AS page_start,
               c.section_title AS section_title,
               c.text AS text,
               collect(DISTINCT e.canonical_name) AS mentioned_entities
        LIMIT 400
        """
        async with driver.session(database=self.settings.neo4j_database) as session:
            cr = await session.run(claims_q, ws_id=ws_str, project_ids=project_ids)
            claims = [dict(r) async for r in cr if str(r["document_id"]) in active_doc_ids]
            chr_res = await session.run(chunks_q, ws_id=ws_str, project_ids=project_ids)
            chunks = [dict(r) async for r in chr_res if str(r["document_id"]) in active_doc_ids]

        events, anomalies = build_timeline_from_graph(claims=claims, chunks=chunks)
        return TimelineResponse(
            workspace_id=workspace_id,
            project_id=project_id,
            total_events=len(events),
            earliest_date=events[0].date_iso if events else None,
            latest_date=events[-1].date_iso if events else None,
            events=events,
            temporal_anomalies=anomalies,
        )

    async def list_findings(
        self,
        *,
        workspace_id: uuid.UUID,
        user: User,
        project_id: uuid.UUID | None = None,
        finding_type: FindingType | None = None,
        severity: FindingSeverity | None = None,
        status: FindingStatus | None = None,
        page: int = 1,
        page_size: int = 25,
    ) -> tuple[list[AuditFinding], int]:
        await self.ws_service.assert_access(
            workspace_id=workspace_id, user=user, min_role=UserRole.VIEWER
        )
        base = select(AuditFinding).where(AuditFinding.workspace_id == workspace_id)
        if project_id is not None:
            base = base.where(AuditFinding.project_id == project_id)
        if finding_type is not None:
            base = base.where(AuditFinding.finding_type == finding_type)
        if severity is not None:
            base = base.where(AuditFinding.severity == severity)
        if status is not None:
            base = base.where(AuditFinding.status == status)

        total = int((await self.db.execute(select(func.count()).select_from(base.subquery()))).scalar_one())
        rows = (
            await self.db.execute(
                base.order_by(AuditFinding.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).scalars().all()
        return list(rows), total

    async def update_finding_status(
        self, *, finding_id: uuid.UUID, status: FindingStatus, user: User
    ) -> AuditFinding:
        finding = await self.db.get(AuditFinding, finding_id)
        if finding is None:
            raise NotFoundError("Audit finding not found.")
        await self.ws_service.assert_access(
            workspace_id=finding.workspace_id, user=user, min_role=UserRole.ANALYST
        )
        finding.status = status
        finding.reviewed_by = user.id
        await self.db.flush()

        await self.audit.record(
            action="auditing.finding_status_update",
            organization_id=user.organization_id,
            workspace_id=finding.workspace_id,
            user_id=user.id,
            resource_type="audit_finding",
            resource_id=finding.id,
            metadata={"new_status": status.value},
        )
        return finding
