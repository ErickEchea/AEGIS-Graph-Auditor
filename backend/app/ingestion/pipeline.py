"""10-Stage Recoverable Document Ingestion Pipeline with Checkpoints & Idempotency."""

from __future__ import annotations

import hashlib
import json
import shutil
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_sync_session_factory
from app.core.exceptions import ValidationError
from app.core.logging import get_logger
from app.ingestion.chunker import build_structural_chunks
from app.ingestion.cleaner import clean_extracted_document
from app.ingestion.entity_resolution import resolve_entities
from app.ingestion.extractor_ner import extract_entities_and_claims_for_chunk
from app.ingestion.extractors.base import extract_document_content
from app.ingestion.graph_builder import KnowledgeGraphBuilder
from app.ingestion.schemas import (
    DocumentChunk,
    ExtractedDocument,
    VerifiedClaim,
    VerifiedMention,
)
from app.integrations.antivirus.base import get_antivirus_adapter
from app.integrations.embeddings.base import EmbeddingPort
from app.integrations.embeddings.ollama_adapter import OllamaEmbeddingAdapter
from app.integrations.llm.base import LLMPort
from app.integrations.llm.ollama_adapter import OllamaLLMAdapter
from app.models.audit import AuditLog
from app.models.documents import Document, DocumentVersion, IngestionJob, IngestionJobEvent, Project
from app.models.enums import MergeCandidateStatus, PipelineStatus
from app.models.identity import Workspace
from app.models.knowledge import EntityMergeCandidate
from app.security.storage import IsolatedFileStorage
from app.workers.events import publish_job_progress_sync

logger = get_logger(__name__)


class JobCancelledException(Exception):
    """Raised internally when a user cancels an active ingestion job."""


def _is_cancelled(db: Session, job_id: uuid.UUID) -> bool:
    status_val = db.execute(
        select(IngestionJob.status).where(IngestionJob.id == job_id)
    ).scalar_one_or_none()
    return status_val == PipelineStatus.CANCELLED


def _transition(
    db: Session,
    *,
    job: IngestionJob,
    doc: Document,
    version: DocumentVersion,
    status: PipelineStatus,
    stage: str,
    progress_pct: int,
    message: str,
    details: dict[str, Any] | None = None,
) -> None:
    now = datetime.now(UTC)
    job.status = status
    job.current_stage = stage
    job.progress_pct = progress_pct
    job.updated_at = now
    doc.status = status
    doc.updated_at = now
    version.status = status
    version.updated_at = now

    db.add(
        IngestionJobEvent(
            job_id=job.id,
            stage=stage,
            status="error" if status == PipelineStatus.FAILED else "ok",
            message=message,
            details_json=details or {},
        )
    )
    db.commit()
    publish_job_progress_sync(
        job_id=job.id,
        status=status.value,
        stage=stage,
        progress_pct=progress_pct,
        message=message,
        details=details,
    )


def _checkpoint_dir(storage: IsolatedFileStorage, job_id: uuid.UUID) -> Path:
    path = storage.root / "temp" / str(job_id)
    path.mkdir(parents=True, exist_ok=True)
    return path


def run_ingestion_pipeline(
    job_id_str: str,
    *,
    llm_adapter: LLMPort | None = None,
    embedding_adapter: EmbeddingPort | None = None,
    graph_builder: KnowledgeGraphBuilder | None = None,
) -> dict[str, Any]:
    """Executes all 10 stages with checkpoints, idempotent Neo4j upserts, and real integrity checks."""
    settings = get_settings()
    job_id = uuid.UUID(job_id_str)
    session_factory = get_sync_session_factory()
    storage = IsolatedFileStorage(settings.storage_root_path)
    owns_builder = graph_builder is None
    builder = graph_builder or KnowledgeGraphBuilder()
    stage_timings: dict[str, float] = {}
    t_pipeline_start = time.perf_counter()

    try:
        with session_factory() as db:
            job = db.get(IngestionJob, job_id)
            if job is None:
                raise ValueError(f"IngestionJob {job_id} not found.")
            if job.status in (
                PipelineStatus.COMPLETED,
                PipelineStatus.PARTIAL,
                PipelineStatus.CANCELLED,
            ):
                return {"job_id": str(job.id), "status": job.status.value, "skipped": True}

            doc = db.get(Document, job.document_id)
            version = db.get(DocumentVersion, job.document_version_id)
            workspace = db.get(Workspace, job.workspace_id)
            project = db.get(Project, job.project_id)
            if not all((doc, version, workspace, project)):
                raise ValueError("Missing parent document, version, workspace, or project record.")
            assert doc and version and workspace and project

            job.attempt_count += 1
            if job.started_at is None:
                job.started_at = datetime.now(UTC)
            db.commit()

            checkpoint: dict[str, Any] = dict(job.checkpoint_json or {})
            ckpt_dir = _checkpoint_dir(storage, job.id)

            llm = llm_adapter or OllamaLLMAdapter(model_name=workspace.default_llm_model)
            embedder = embedding_adapter or OllamaEmbeddingAdapter(
                model_name=workspace.default_embedding_model,
                expected_dim=workspace.default_embedding_dim,
            )

            try:
                # --------------------------------------------------------------
                # STAGE 2: VALIDATING (Integrity, SHA-256 verification, AV scan)
                # --------------------------------------------------------------
                if _is_cancelled(db, job.id):
                    raise JobCancelledException()
                t0 = time.perf_counter()
                _transition(
                    db,
                    job=job,
                    doc=doc,
                    version=version,
                    status=PipelineStatus.VALIDATING,
                    stage="VALIDATING",
                    progress_pct=10,
                    message="Verifying file integrity, SHA-256 digest, and security scan.",
                )
                raw_bytes = storage.read_bytes(version.storage_key)
                actual_sha = hashlib.sha256(raw_bytes).hexdigest()
                if actual_sha != version.sha256_hash:
                    raise ValidationError(
                        "Stored document integrity mismatch (SHA-256 check failed).",
                        code="INTEGRITY_MISMATCH",
                    )
                av_res = get_antivirus_adapter().scan_bytes(raw_bytes)
                checkpoint["validated"] = True
                job.checkpoint_json = checkpoint
                db.commit()
                stage_timings["validating_s"] = round(time.perf_counter() - t0, 3)

                # --------------------------------------------------------------
                # STAGE 3: EXTRACTING (PyMuPDF + OCR / python-docx / TXT / MD)
                # --------------------------------------------------------------
                if _is_cancelled(db, job.id):
                    raise JobCancelledException()
                t0 = time.perf_counter()
                extracted_path = ckpt_dir / "extracted.json"
                _transition(
                    db,
                    job=job,
                    doc=doc,
                    version=version,
                    status=PipelineStatus.EXTRACTING,
                    stage="EXTRACTING",
                    progress_pct=22,
                    message=f"Extracting structured content from .{version.file_extension} document.",
                )
                if checkpoint.get("extracted") and extracted_path.is_file():
                    extracted = ExtractedDocument.model_validate_json(
                        extracted_path.read_text(encoding="utf-8")
                    )
                else:
                    raw_extracted = extract_document_content(
                        extension=version.file_extension,
                        content=raw_bytes,
                        enable_ocr=settings.enable_ocr,
                        ocr_languages=settings.ocr_languages,
                    )
                    extracted = clean_extracted_document(raw_extracted)
                    extracted_path.write_text(extracted.model_dump_json(), encoding="utf-8")
                    checkpoint["extracted"] = True
                    job.checkpoint_json = checkpoint

                version.page_count = extracted.page_count
                version.unreadable_pages_count = extracted.unreadable_pages_count
                version.ocr_applied = extracted.ocr_applied
                version.metadata_json = {
                    **(version.metadata_json or {}),
                    **extracted.metadata,
                    "antivirus_engine": av_res.engine,
                    "unreadable_pages": [
                        {"page": p.page_number, "reason": p.unreadable_reason}
                        for p in extracted.pages
                        if not p.readable
                    ],
                }
                db.commit()
                stage_timings["extracting_s"] = round(time.perf_counter() - t0, 3)

                # --------------------------------------------------------------
                # STAGE 4: CHUNKING (Semantic-structural with provenance offsets)
                # --------------------------------------------------------------
                if _is_cancelled(db, job.id):
                    raise JobCancelledException()
                t0 = time.perf_counter()
                chunks_path = ckpt_dir / "chunks.json"
                _transition(
                    db,
                    job=job,
                    doc=doc,
                    version=version,
                    status=PipelineStatus.CHUNKING,
                    stage="CHUNKING",
                    progress_pct=34,
                    message="Building semantic-structural chunks preserving page and offset traceability.",
                )
                if checkpoint.get("chunked") and chunks_path.is_file():
                    chunks = [
                        DocumentChunk.model_validate(item)
                        for item in json.loads(chunks_path.read_text(encoding="utf-8"))
                    ]
                else:
                    chunks = build_structural_chunks(
                        extracted=extracted,
                        workspace_id=str(workspace.id),
                        project_id=str(project.id),
                        document_id=str(doc.id),
                        document_version_id=str(version.id),
                        document_filename=doc.original_filename,
                        chunk_size=workspace.chunk_size,
                        chunk_overlap=workspace.chunk_overlap,
                    )
                    chunks_path.write_text(
                        json.dumps([c.model_dump() for c in chunks], ensure_ascii=False),
                        encoding="utf-8",
                    )
                    checkpoint["chunked"] = True
                    job.checkpoint_json = checkpoint
                    db.commit()

                if not chunks and extracted.unreadable_pages_count == 0:
                    raise ValidationError(
                        "No readable text content could be extracted from the document.",
                        code="EMPTY_DOCUMENT_CONTENT",
                    )
                stage_timings["chunking_s"] = round(time.perf_counter() - t0, 3)

                # --------------------------------------------------------------
                # STAGE 5: EMBEDDING (Batched Ollama + reuse unchanged chunks)
                # --------------------------------------------------------------
                if _is_cancelled(db, job.id):
                    raise JobCancelledException()
                t0 = time.perf_counter()
                emb_info = embedder.info
                _transition(
                    db,
                    job=job,
                    doc=doc,
                    version=version,
                    status=PipelineStatus.EMBEDDING,
                    stage="EMBEDDING",
                    progress_pct=48,
                    message=f"Generating {emb_info.dimensions}d embeddings with {emb_info.model_name}.",
                    details={"chunks": len(chunks), "embedding_model": emb_info.model_name},
                )
                reusable = builder.fetch_reusable_embeddings(
                    workspace_id=str(workspace.id),
                    text_hashes=[c.text_hash for c in chunks if c.embedding is None],
                    embedding_model=emb_info.model_name,
                )
                to_embed_indices: list[int] = []
                for idx, ch in enumerate(chunks):
                    if ch.embedding is not None and len(ch.embedding) == emb_info.dimensions:
                        continue
                    cached_vec = reusable.get(ch.text_hash)
                    if cached_vec is not None and len(cached_vec) == emb_info.dimensions:
                        ch.embedding = cached_vec
                        ch.embedding_model = emb_info.model_name
                        ch.embedding_model_version = emb_info.model_version
                        ch.embedding_dim = emb_info.dimensions
                    else:
                        to_embed_indices.append(idx)

                if to_embed_indices:
                    new_vectors = embedder.embed_documents(
                        [chunks[i].text for i in to_embed_indices]
                    )
                    for i, vec in zip(to_embed_indices, new_vectors, strict=True):
                        chunks[i].embedding = vec
                        chunks[i].embedding_model = emb_info.model_name
                        chunks[i].embedding_model_version = emb_info.model_version
                        chunks[i].embedding_dim = emb_info.dimensions

                chunks_path.write_text(
                    json.dumps([c.model_dump() for c in chunks], ensure_ascii=False),
                    encoding="utf-8",
                )
                version.embedding_model = emb_info.model_name
                version.embedding_model_version = emb_info.model_version
                version.embedding_dim = emb_info.dimensions
                checkpoint["embedded"] = True
                job.checkpoint_json = checkpoint
                db.commit()
                stage_timings["embedding_s"] = round(time.perf_counter() - t0, 3)

                # --------------------------------------------------------------
                # STAGE 6: ENTITY & CLAIM EXTRACTION (Structured JSON + Verifier)
                # --------------------------------------------------------------
                if _is_cancelled(db, job.id):
                    raise JobCancelledException()
                t0 = time.perf_counter()
                llm_id = llm.identity
                ner_path = ckpt_dir / "ner_re.json"
                _transition(
                    db,
                    job=job,
                    doc=doc,
                    version=version,
                    status=PipelineStatus.ENTITY_EXTRACTION,
                    stage="ENTITY_EXTRACTION",
                    progress_pct=64,
                    message=f"Extracting entities and verifiable claims with {llm_id.model_name}.",
                    details={"chunks": len(chunks), "llm_model": llm_id.model_name},
                )

                all_mentions: list[VerifiedMention] = []
                all_claims: list[VerifiedClaim] = []
                completed_chunk_ids: set[str] = set()
                chunk_ner_failures = 0
                discarded_claims_total = 0

                if ner_path.is_file():
                    saved_ner = json.loads(ner_path.read_text(encoding="utf-8"))
                    all_mentions = [
                        VerifiedMention.model_validate(m) for m in saved_ner.get("mentions", [])
                    ]
                    all_claims = [
                        VerifiedClaim.model_validate(c) for c in saved_ner.get("claims", [])
                    ]
                    completed_chunk_ids = set(saved_ner.get("completed_chunk_ids", []))

                for idx, chunk in enumerate(chunks):
                    if chunk.chunk_id in completed_chunk_ids:
                        continue
                    if _is_cancelled(db, job.id):
                        raise JobCancelledException()
                    try:
                        c_mentions, c_claims, c_stats = extract_entities_and_claims_for_chunk(
                            chunk=chunk, llm=llm
                        )
                        all_mentions.extend(c_mentions)
                        all_claims.extend(c_claims)
                        discarded_claims_total += int(c_stats.get("claims_discarded", 0))
                        completed_chunk_ids.add(chunk.chunk_id)
                        ner_path.write_text(
                            json.dumps(
                                {
                                    "completed_chunk_ids": list(completed_chunk_ids),
                                    "mentions": [m.model_dump() for m in all_mentions],
                                    "claims": [c.model_dump() for c in all_claims],
                                },
                                ensure_ascii=False,
                            ),
                            encoding="utf-8",
                        )
                    except Exception as exc:
                        chunk_ner_failures += 1
                        logger.warning(
                            "chunk_ner_failed",
                            job_id=str(job.id),
                            chunk_id=chunk.chunk_id,
                            error=str(exc),
                        )

                    # Incremental progress broadcast between 64% and 78%
                    if len(chunks) > 0:
                        pct = 64 + int(((idx + 1) / len(chunks)) * 14)
                        job.progress_pct = pct
                        db.commit()
                        publish_job_progress_sync(
                            job_id=job.id,
                            status=PipelineStatus.ENTITY_EXTRACTION.value,
                            stage="ENTITY_EXTRACTION",
                            progress_pct=pct,
                            message=f"Analyzed chunk {idx + 1}/{len(chunks)} for entities and claims.",
                        )

                version.extraction_model = llm_id.model_version
                checkpoint["ner_completed_chunks"] = len(completed_chunk_ids)
                job.checkpoint_json = checkpoint
                db.commit()
                stage_timings["entity_extraction_s"] = round(time.perf_counter() - t0, 3)

                # --------------------------------------------------------------
                # STAGE 7: ENTITY RESOLUTION (Deterministic + Ambiguous Review Queue)
                # --------------------------------------------------------------
                if _is_cancelled(db, job.id):
                    raise JobCancelledException()
                t0 = time.perf_counter()
                _transition(
                    db,
                    job=job,
                    doc=doc,
                    version=version,
                    status=PipelineStatus.ENTITY_RESOLUTION,
                    stage="ENTITY_RESOLUTION",
                    progress_pct=82,
                    message="Resolving canonical entities and queuing ambiguous candidates for review.",
                )
                existing_entities = builder.fetch_workspace_entities(workspace_id=str(workspace.id))
                entity_map, merge_proposals = resolve_entities(
                    workspace_id=str(workspace.id),
                    mentions=all_mentions,
                    existing_entities=existing_entities,
                    embedder=embedder,
                )

                for prop in merge_proposals:
                    stmt = (
                        pg_insert(EntityMergeCandidate)
                        .values(
                            id=uuid.uuid4(),
                            workspace_id=workspace.id,
                            source_entity_neo4j_id=prop.source_entity_id,
                            target_entity_neo4j_id=prop.target_entity_id,
                            source_name=prop.source_name,
                            target_name=prop.target_name,
                            entity_type=prop.entity_type,
                            similarity_score=prop.similarity_score,
                            match_reason=prop.match_reason,
                            status=MergeCandidateStatus.PENDING,
                        )
                        .on_conflict_do_nothing(constraint="uq_merge_candidates_ws_pair")
                    )
                    db.execute(stmt)
                db.commit()
                stage_timings["entity_resolution_s"] = round(time.perf_counter() - t0, 3)

                # --------------------------------------------------------------
                # STAGE 8: GRAPH BUILDING (Transactional Idempotent Neo4j Upsert)
                # --------------------------------------------------------------
                if _is_cancelled(db, job.id):
                    raise JobCancelledException()
                t0 = time.perf_counter()
                _transition(
                    db,
                    job=job,
                    doc=doc,
                    version=version,
                    status=PipelineStatus.GRAPH_BUILDING,
                    stage="GRAPH_BUILDING",
                    progress_pct=90,
                    message="Persisting chunks, entities, reified claims, and evidence links in Neo4j.",
                )
                write_counts = builder.write_document_graph(
                    organization_id=str(workspace.organization_id),
                    workspace_id=str(workspace.id),
                    workspace_name=workspace.name,
                    project_id=str(project.id),
                    project_name=project.name,
                    project_code=project.code,
                    document_id=str(doc.id),
                    document_filename=doc.original_filename,
                    classification=doc.classification.value,
                    version_id=str(version.id),
                    version_number=version.version_number,
                    sha256_hash=version.sha256_hash,
                    page_count=extracted.page_count,
                    extraction_model=llm_id.model_version,
                    embedding_model=emb_info.model_name,
                    embedding_model_version=emb_info.model_version,
                    embedding_dim=emb_info.dimensions,
                    chunks=chunks,
                    mentions=all_mentions,
                    claims=all_claims,
                    entity_map=entity_map,
                )
                stage_timings["graph_building_s"] = round(time.perf_counter() - t0, 3)

                # --------------------------------------------------------------
                # STAGE 9: VALIDATION & INDEXING INTEGRITY CHECK
                # --------------------------------------------------------------
                t0 = time.perf_counter()
                _transition(
                    db,
                    job=job,
                    doc=doc,
                    version=version,
                    status=PipelineStatus.INDEXING,
                    stage="INDEXING",
                    progress_pct=96,
                    message="Validating graph referential integrity, page references, and embeddings.",
                )
                validation = builder.validate_version_graph(
                    workspace_id=str(workspace.id),
                    version_id=str(version.id),
                    expected_chunks=len(chunks),
                    expected_dim=emb_info.dimensions,
                )
                if not validation.valid:
                    raise RuntimeError(
                        "Graph validation failed: " + "; ".join(validation.issues)
                    )
                stage_timings["validation_s"] = round(time.perf_counter() - t0, 3)

                # --------------------------------------------------------------
                # STAGE 10: FINALIZATION (COMPLETED or PARTIAL)
                # --------------------------------------------------------------
                is_partial = (extracted.unreadable_pages_count > 0) or (chunk_ner_failures > 0)
                final_status = PipelineStatus.PARTIAL if is_partial else PipelineStatus.COMPLETED
                final_msg = (
                    f"Ingestion finished with partial coverage "
                    f"(unreadable_pages={extracted.unreadable_pages_count}, failed_chunks={chunk_ner_failures})."
                    if is_partial
                    else f"Ingestion completed: {validation.chunks_verified} chunks, "
                    f"{validation.entities_verified} entities, {validation.claims_verified} claims indexed."
                )

                version.chunk_count = validation.chunks_verified
                version.entity_count = validation.entities_verified
                version.claim_count = validation.claims_verified
                doc.current_version_id = version.id
                job.completed_at = datetime.now(UTC)
                job.metrics_json = {
                    "timings": stage_timings,
                    "total_duration_s": round(time.perf_counter() - t_pipeline_start, 3),
                    "chunks": validation.chunks_verified,
                    "entities": validation.entities_verified,
                    "claims": validation.claims_verified,
                    "write_counts": write_counts,
                    "reused_embeddings": len(chunks) - len(to_embed_indices),
                    "discarded_ungrounded_claims": discarded_claims_total,
                    "chunk_ner_failures": chunk_ner_failures,
                    "unreadable_pages_count": extracted.unreadable_pages_count,
                    "merge_candidates_proposed": len(merge_proposals),
                }
                _transition(
                    db,
                    job=job,
                    doc=doc,
                    version=version,
                    status=final_status,
                    stage=final_status.value,
                    progress_pct=100,
                    message=final_msg,
                    details=job.metrics_json,
                )
                db.add(
                    AuditLog(
                        correlation_id=str(job.id),
                        organization_id=workspace.organization_id,
                        workspace_id=workspace.id,
                        user_id=job.created_by,
                        action="document.ingestion_completed",
                        resource_type="document",
                        resource_id=str(doc.id),
                        outcome="success" if not is_partial else "partial",
                        duration_ms=int((time.perf_counter() - t_pipeline_start) * 1000),
                        metadata_json={
                            "version_id": str(version.id),
                            "chunks": validation.chunks_verified,
                            "entities": validation.entities_verified,
                            "claims": validation.claims_verified,
                        },
                    )
                )
                db.commit()
                shutil.rmtree(ckpt_dir, ignore_errors=True)
                return {"job_id": str(job.id), "status": final_status.value, "metrics": job.metrics_json}

            except JobCancelledException:
                job.completed_at = datetime.now(UTC)
                _transition(
                    db,
                    job=job,
                    doc=doc,
                    version=version,
                    status=PipelineStatus.CANCELLED,
                    stage="CANCELLED",
                    progress_pct=job.progress_pct,
                    message="Ingestion cancelled by user request.",
                )
                shutil.rmtree(ckpt_dir, ignore_errors=True)
                return {"job_id": str(job.id), "status": PipelineStatus.CANCELLED.value}

            except Exception as exc:
                job.error_code = getattr(exc, "code", type(exc).__name__)
                job.error_message = str(exc)[:2000]
                job.completed_at = datetime.now(UTC)
                _transition(
                    db,
                    job=job,
                    doc=doc,
                    version=version,
                    status=PipelineStatus.FAILED,
                    stage="FAILED",
                    progress_pct=job.progress_pct,
                    message=f"Pipeline failed: {str(exc)[:400]}",
                    details={"error_code": job.error_code},
                )
                raise
    finally:
        if owns_builder:
            builder.close()
