"""Strict Pydantic v2 schemas for Hybrid GraphRAG query understanding, generation, and verified citations."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.schemas.graph import SubgraphResponse


class QueryIntent(enum.StrEnum):
    FACT_LOOKUP = "fact_lookup"
    CROSS_DOCUMENT_RELATION = "cross_document_relation"
    CLAUSE_COMPARISON = "clause_comparison"
    INCONSISTENCY_CHECK = "inconsistency_check"
    TIMELINE_ANALYSIS = "timeline_analysis"
    ENTITY_PROFILE = "entity_profile"
    MULTI_HOP_DISCOVERY = "multi_hop_discovery"


class QueryUnderstandingOutput(BaseModel):
    intent: QueryIntent = QueryIntent.CROSS_DOCUMENT_RELATION
    mentioned_entities: list[str] = Field(default_factory=list, max_length=12)
    target_entity_types: list[str] = Field(default_factory=list, max_length=6)
    relationship_concepts: list[str] = Field(default_factory=list, max_length=8)
    requires_comparison: bool = False
    requires_multi_hop: bool = True
    lexical_keywords: list[str] = Field(default_factory=list, max_length=12)


class LLMGroundedFinding(BaseModel):
    statement: str = Field(..., min_length=5, max_length=800)
    evidence_refs: list[str] = Field(default_factory=list, max_length=10)
    confidence: float = Field(default=0.75, ge=0.0, le=1.0)


class LLMGroundedAnswerSchema(BaseModel):
    insufficient_evidence: bool = False
    direct_answer: str = Field(..., min_length=5, max_length=3000)
    findings: list[LLMGroundedFinding] = Field(default_factory=list, max_length=12)
    limitations: str = Field(default="", max_length=800)
    confidence: float = Field(default=0.7, ge=0.0, le=1.0)

    @field_validator("findings", mode="before")
    @classmethod
    def _filter_valid_findings(cls, value: Any) -> list[Any]:
        if not isinstance(value, list):
            return []
        kept: list[Any] = []
        for item in value:
            if isinstance(item, LLMGroundedFinding):
                kept.append(item)
                continue
            if not isinstance(item, dict):
                continue
            stmt = str(item.get("statement") or "").strip()
            if len(stmt) < 5:
                continue
            refs = item.get("evidence_refs") or []
            if isinstance(refs, str):
                refs = [refs]
            conf = item.get("confidence", 0.75)
            try:
                conf_f = max(0.0, min(1.0, float(conf)))
            except (TypeError, ValueError):
                conf_f = 0.75
            kept.append(
                {
                    "statement": stmt[:800],
                    "evidence_refs": [str(r) for r in refs if r][:10],
                    "confidence": conf_f,
                }
            )
        return kept[:12]


class VerifiedCitationOut(BaseModel):
    citation_label: str  # E1, E2...
    evidence_id: str | None = None
    chunk_id: str
    claim_id: str | None = None
    document_id: str
    document_version_id: str
    filename: str
    version_number: int = 1
    uploaded_at: datetime | None = None
    page_start: int
    page_end: int
    char_start: int
    char_end: int
    section_title: str = ""
    quote_excerpt: str
    relevance_score: float = 0.0
    retrieval_channels: list[str] = Field(default_factory=list)
    supported_relationship: str | None = None


class VerifiedFindingOut(BaseModel):
    statement: str
    confidence: float
    citations: list[str] = Field(default_factory=list)


class InvolvedEntityOut(BaseModel):
    entity_id: str
    canonical_name: str
    entity_type: str
    document_count: int = 0


class DiscoveredRelationshipOut(BaseModel):
    claim_id: str
    subject_name: str
    predicate: str
    object_name: str
    confidence: float
    clause_ref: str | None = None
    supporting_citations: list[str] = Field(default_factory=list)


class RetrievalMetricsOut(BaseModel):
    vector_hits: int = 0
    fulltext_hits: int = 0
    graph_claims: int = 0
    fused_candidates: int = 0
    max_vector_score: float = 0.0
    latency_ms: int = 0


class GraphRAGQueryRequest(BaseModel):
    workspace_id: uuid.UUID
    project_id: uuid.UUID | None = None
    session_id: uuid.UUID | None = None
    question: str = Field(..., min_length=3, max_length=2000)
    top_k: int = Field(default=8, ge=3, le=20)
    max_hops: int = Field(default=2, ge=1, le=3)


class GraphRAGQueryResponse(BaseModel):
    query_run_id: uuid.UUID
    session_id: uuid.UUID
    question: str
    intent: QueryIntent
    has_sufficient_evidence: bool
    direct_answer: str
    findings: list[VerifiedFindingOut] = Field(default_factory=list)
    entities_involved: list[InvolvedEntityOut] = Field(default_factory=list)
    relationships_found: list[DiscoveredRelationshipOut] = Field(default_factory=list)
    citations: list[VerifiedCitationOut] = Field(default_factory=list)
    confidence: float
    limitations: str
    llm_model: str
    embedding_model: str
    retrieval_metrics: RetrievalMetricsOut
    subgraph: SubgraphResponse
    created_at: datetime


class QuerySessionOut(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    project_id: uuid.UUID | None
    title: str
    runs_count: int = 0
    created_at: datetime
    updated_at: datetime


class QueryRunSummaryOut(BaseModel):
    id: uuid.UUID
    session_id: uuid.UUID
    question_text: str
    answer_markdown: str
    has_sufficient_evidence: bool
    confidence_score: float
    limitations_text: str | None
    structured_findings_json: dict[str, Any]
    subgraph_snapshot_json: dict[str, Any]
    citations: list[VerifiedCitationOut] = Field(default_factory=list)
    vector_hits_count: int
    fulltext_hits_count: int
    graph_nodes_count: int
    latency_ms: int
    llm_model: str
    embedding_model: str
    created_at: datetime
