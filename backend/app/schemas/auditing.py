"""Pydantic v2 schemas for Smart Auditing (Clause Comparator, Inconsistencies, Hidden Relations, Timeline) and PDF Reports."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import FindingSeverity, FindingStatus, FindingType, ReportStatus

ANALYTICAL_SIGNAL_DISCLAIMER = (
    "Las similitudes y diferencias identificadas constituyen señales analíticas automatizadas "
    "basadas en recuperación semántica, léxica y de grafo; no representan equivalencia jurídica "
    "ni dictamen legal certificado y requieren validación humana."
)


class FindingEvidenceRef(BaseModel):
    document_id: str
    document_version_id: str | None = None
    filename: str
    page_start: int = 1
    page_end: int = 1
    chunk_id: str | None = None
    claim_id: str | None = None
    quote: str
    side: str = "supporting"  # supporting | A | B | conflicting


class AuditFindingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    project_id: uuid.UUID | None
    finding_type: FindingType
    severity: FindingSeverity
    title: str
    summary: str
    analysis_json: dict[str, Any] = Field(default_factory=dict)
    evidences_json: list[dict[str, Any]] = Field(default_factory=list)
    confidence_score: float
    status: FindingStatus
    created_by: uuid.UUID | None
    reviewed_by: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


class FindingStatusUpdate(BaseModel):
    status: FindingStatus


class AuditScanRequest(BaseModel):
    workspace_id: uuid.UUID
    project_id: uuid.UUID | None = None
    persist_findings: bool = True


class AuditScanResponse(BaseModel):
    workspace_id: uuid.UUID
    project_id: uuid.UUID | None = None
    scan_type: str
    total_detected: int
    findings: list[AuditFindingOut] = Field(default_factory=list)
    disclaimer: str = ANALYTICAL_SIGNAL_DISCLAIMER


class ClauseComparisonRequest(BaseModel):
    workspace_id: uuid.UUID
    document_a_id: uuid.UUID
    document_b_id: uuid.UUID
    min_similarity: float = Field(default=0.45, ge=0.1, le=0.99)
    persist_findings: bool = True


class ClauseMatchItem(BaseModel):
    chunk_a_id: str
    clause_a_title: str
    clause_a_page: int
    clause_a_excerpt: str
    chunk_b_id: str
    clause_b_title: str
    clause_b_page: int
    clause_b_excerpt: str
    semantic_similarity: float
    lexical_similarity: float
    combined_score: float
    shared_signals: list[str] = Field(default_factory=list)
    textual_differences: list[str] = Field(default_factory=list)
    analytical_note: str


class ClauseComparisonResponse(BaseModel):
    workspace_id: uuid.UUID
    document_a_id: uuid.UUID
    document_a_filename: str
    document_b_id: uuid.UUID
    document_b_filename: str
    total_clauses_a: int
    total_clauses_b: int
    matches: list[ClauseMatchItem] = Field(default_factory=list)
    persisted_finding_ids: list[uuid.UUID] = Field(default_factory=list)
    disclaimer: str = ANALYTICAL_SIGNAL_DISCLAIMER


class TimelineEventOut(BaseModel):
    date_iso: str
    date_raw: str
    event_kind: str  # effective_date | expiry_date | document_date
    title: str
    description: str
    entities_involved: list[str] = Field(default_factory=list)
    document_id: str
    document_version_id: str | None = None
    filename: str
    page_start: int = 1
    quote: str
    claim_id: str | None = None


class TimelineResponse(BaseModel):
    workspace_id: uuid.UUID
    project_id: uuid.UUID | None = None
    total_events: int
    earliest_date: str | None = None
    latest_date: str | None = None
    events: list[TimelineEventOut] = Field(default_factory=list)
    temporal_anomalies: list[dict[str, Any]] = Field(default_factory=list)


class ReportCreateRequest(BaseModel):
    workspace_id: uuid.UUID
    project_id: uuid.UUID | None = None
    title: str = Field(..., min_length=3, max_length=220)
    report_type: Literal["executive_audit", "project_dossier", "inconsistencies_brief"] = (
        "executive_audit"
    )
    query_run_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)
    include_findings: bool = True
    include_timeline: bool = True


class ReportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    project_id: uuid.UUID | None
    title: str
    report_type: str
    parameters_json: dict[str, Any] = Field(default_factory=dict)
    status: ReportStatus
    file_size_bytes: int | None
    sha256_hash: str | None
    generated_by: uuid.UUID
    created_at: datetime
    completed_at: datetime | None
