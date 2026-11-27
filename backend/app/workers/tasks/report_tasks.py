"""Celery asynchronous task generating verifiable ReportLab PDF reports on the `reports` queue."""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime
from typing import Any

from neo4j import GraphDatabase
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, selectinload

from app.auditing.timeline_analyzer import build_timeline_from_graph
from app.core.config import get_settings
from app.core.logging import get_logger
from app.models.audit import AuditFinding, Report
from app.models.documents import Document, DocumentVersion, Project
from app.models.enums import ReportStatus
from app.models.identity import User, Workspace
from app.models.knowledge import QueryRun
from app.reports.pdf_generator import build_audit_report_pdf
from app.security.storage import IsolatedFileStorage
from app.workers.celery_app import celery_app

logger = get_logger(__name__)


def _collect_neo4j_report_data(
    *,
    workspace_id: str,
    project_ids: list[str],
    active_doc_ids: set[str],
    include_timeline: bool,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    if not project_ids or not active_doc_ids:
        return [], [], []

    settings = get_settings()
    driver = GraphDatabase.driver(
        settings.neo4j_uri, auth=(settings.neo4j_user, settings.neo4j_password)
    )
    try:
        with driver.session(database=settings.neo4j_database) as session:
            ent_res = session.run(
                """
                MATCH (e:Entity {workspace_id: $ws_id, status: 'active'})
                RETURN e.canonical_name AS canonical_name,
                       e.entity_type AS entity_type,
                       coalesce(e.document_count, 0) AS document_count,
                       coalesce(e.mention_count, 0) AS mention_count
                ORDER BY coalesce(e.document_count, 0) DESC, coalesce(e.mention_count, 0) DESC
                LIMIT 35
                """,
                ws_id=workspace_id,
            )
            entities = [dict(r) for r in ent_res]

            cl_res = session.run(
                """
                MATCH (cl:Claim {workspace_id: $ws_id, is_active: true})
                MATCH (cl)-[:SUBJECT]->(subj:Entity {workspace_id: $ws_id, status: 'active'})
                MATCH (cl)-[:OBJECT]->(obj:Entity {workspace_id: $ws_id, status: 'active'})
                MATCH (cl)-[ev:SUPPORTED_BY]->(c:Chunk {workspace_id: $ws_id, is_current: true})
                WHERE c.project_id IN $project_ids
                RETURN DISTINCT
                       cl.claim_id AS claim_id,
                       cl.predicate AS predicate,
                       cl.confidence AS confidence,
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
                ORDER BY cl.confidence DESC
                LIMIT 40
                """,
                ws_id=workspace_id,
                project_ids=project_ids,
            )
            claims = [dict(r) for r in cl_res if str(r["document_id"]) in active_doc_ids]

            timeline_dicts: list[dict[str, Any]] = []
            if include_timeline:
                ch_res = session.run(
                    """
                    MATCH (c:Chunk {workspace_id: $ws_id, is_current: true})
                    WHERE c.project_id IN $project_ids
                    RETURN c.chunk_id AS chunk_id,
                           c.document_id AS document_id,
                           c.document_version_id AS document_version_id,
                           c.document_filename AS filename,
                           c.page_start AS page_start,
                           c.section_title AS section_title,
                           c.text AS text
                    LIMIT 250
                    """,
                    ws_id=workspace_id,
                    project_ids=project_ids,
                )
                chunks = [dict(r) for r in ch_res if str(r["document_id"]) in active_doc_ids]
                events, _ = build_timeline_from_graph(claims=claims, chunks=chunks)
                timeline_dicts = [e.model_dump() for e in events]

            return entities, claims, timeline_dicts
    finally:
        driver.close()


@celery_app.task(
    name="aegis.reports.generate_pdf",
    queue="reports",
    bind=True,
    max_retries=1,
    soft_time_limit=180,
    time_limit=240,
)
def generate_audit_report_pdf(self: Any, report_id_str: str) -> dict[str, Any]:
    settings = get_settings()
    engine = create_engine(settings.database_url_sync, pool_pre_ping=True)
    report_uuid = uuid.UUID(report_id_str)
    storage = IsolatedFileStorage()

    try:
        with Session(engine) as db:
            report = db.get(Report, report_uuid)
            if report is None:
                logger.error("report_not_found", report_id=report_id_str)
                return {"status": "missing"}

            report.status = ReportStatus.GENERATING
            db.commit()

            ws = db.get(Workspace, report.workspace_id)
            author = db.get(User, report.generated_by)
            project = db.get(Project, report.project_id) if report.project_id else None

            proj_stmt = select(Project.id).where(Project.workspace_id == report.workspace_id)
            if report.project_id is not None:
                proj_stmt = proj_stmt.where(Project.id == report.project_id)
            project_ids = [str(pid) for pid in db.execute(proj_stmt).scalars().all()]

            doc_stmt = (
                select(Document, DocumentVersion)
                .outerjoin(DocumentVersion, DocumentVersion.id == Document.current_version_id)
                .where(
                    Document.workspace_id == report.workspace_id,
                    Document.is_deleted.is_(False),
                )
            )
            if report.project_id is not None:
                doc_stmt = doc_stmt.where(Document.project_id == report.project_id)
            doc_rows = db.execute(doc_stmt.order_by(Document.created_at.desc())).all()
            active_doc_ids = {str(d.id) for d, _ in doc_rows}
            docs_payload = [
                {
                    "id": str(d.id),
                    "filename": d.original_filename,
                    "classification": d.classification.value,
                    "status": d.status.value,
                    "page_count": v.page_count if v else None,
                    "sha256_hash": v.sha256_hash if v else "",
                }
                for d, v in doc_rows
            ]

            params = report.parameters_json or {}
            include_findings = bool(params.get("include_findings", True))
            include_timeline = bool(params.get("include_timeline", True))
            q_ids = [uuid.UUID(q) for q in params.get("query_run_ids", []) if q]

            findings_payload: list[dict[str, Any]] = []
            if include_findings:
                f_stmt = select(AuditFinding).where(AuditFinding.workspace_id == report.workspace_id)
                if report.project_id is not None:
                    f_stmt = f_stmt.where(AuditFinding.project_id == report.project_id)
                f_rows = db.execute(f_stmt.order_by(AuditFinding.created_at.desc()).limit(40)).scalars().all()
                findings_payload = [
                    {
                        "title": f.title,
                        "finding_type": f.finding_type.value,
                        "severity": f.severity.value,
                        "status": f.status.value,
                        "summary": f.summary,
                        "confidence_score": f.confidence_score,
                        "evidences_json": f.evidences_json,
                    }
                    for f in f_rows
                ]

            queries_payload: list[dict[str, Any]] = []
            if q_ids:
                q_rows = (
                    db.execute(
                        select(QueryRun)
                        .options(selectinload(QueryRun.citations))
                        .where(
                            QueryRun.workspace_id == report.workspace_id,
                            QueryRun.id.in_(q_ids),
                        )
                    )
                    .scalars()
                    .all()
                )
                doc_name_map = {str(d.id): d.original_filename for d, _ in doc_rows}
                for qr in q_rows:
                    queries_payload.append(
                        {
                            "question": qr.question_text,
                            "answer": qr.answer_markdown,
                            "citations": [
                                {
                                    "citation_label": c.citation_label,
                                    "filename": doc_name_map.get(str(c.document_id), "Documento"),
                                    "page_start": c.page_start,
                                    "quote_excerpt": c.quote_excerpt,
                                }
                                for c in qr.citations
                            ],
                        }
                    )

            entities, claims, timeline = _collect_neo4j_report_data(
                workspace_id=str(report.workspace_id),
                project_ids=project_ids,
                active_doc_ids=active_doc_ids,
                include_timeline=include_timeline,
            )

            pdf_bytes = build_audit_report_pdf(
                {
                    "title": report.title,
                    "report_type": report.report_type,
                    "workspace_name": ws.name if ws else str(report.workspace_id),
                    "project_name": f"{project.code} — {project.name}" if project else "Todo el espacio",
                    "generated_by_name": author.full_name if author else "Sistema",
                    "generated_at": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
                    "llm_model": ws.default_llm_model if ws else settings.ollama_llm_model,
                    "embedding_model": ws.default_embedding_model if ws else settings.ollama_embedding_model,
                    "documents": docs_payload,
                    "entities": entities,
                    "claims": claims,
                    "findings": findings_payload,
                    "queries": queries_payload,
                    "timeline": timeline,
                }
            )

            storage_key = storage.save_report_bytes(
                workspace_id=report.workspace_id,
                report_id=report.id,
                content=pdf_bytes,
            )
            report.storage_key = storage_key
            report.file_size_bytes = len(pdf_bytes)
            report.sha256_hash = hashlib.sha256(pdf_bytes).hexdigest()
            report.status = ReportStatus.COMPLETED
            report.completed_at = datetime.now(UTC)
            db.commit()

            logger.info(
                "report_pdf_completed",
                report_id=report_id_str,
                bytes=len(pdf_bytes),
                sha256=report.sha256_hash[:16],
            )
            return {"status": "completed", "report_id": report_id_str, "bytes": len(pdf_bytes)}
    except Exception as exc:
        logger.exception("report_pdf_failed", report_id=report_id_str, error=str(exc))
        with Session(engine) as db:
            rep = db.get(Report, report_uuid)
            if rep is not None:
                rep.status = ReportStatus.FAILED
                db.commit()
        raise
    finally:
        engine.dispose()
