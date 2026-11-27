"""Graph exploration, Cytoscape subgraph, entity profile, and relationship directory schemas."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class SubgraphNode(BaseModel):
    id: str
    label: str
    node_type: str  # Entity | Document | Claim
    entity_type: str | None = None
    mention_count: int = 0
    document_count: int = 0
    is_seed: bool = False
    properties: dict[str, Any] = Field(default_factory=dict)


class SubgraphEdge(BaseModel):
    id: str
    source: str
    target: str
    label: str  # predicate or relationship type
    claim_id: str | None = None
    confidence: float = 1.0
    evidence_count: int = 1
    supporting_documents: list[str] = Field(default_factory=list)
    properties: dict[str, Any] = Field(default_factory=dict)


class SubgraphResponse(BaseModel):
    workspace_id: str
    nodes: list[SubgraphNode] = Field(default_factory=list)
    edges: list[SubgraphEdge] = Field(default_factory=list)
    truncated: bool = False
    total_nodes: int = 0
    total_edges: int = 0


class EntitySummaryOut(BaseModel):
    entity_id: str
    canonical_name: str
    normalized_name: str
    entity_type: str
    aliases: list[str] = Field(default_factory=list)
    mention_count: int = 0
    document_count: int = 0


class EvidenceLinkOut(BaseModel):
    evidence_id: str
    chunk_id: str
    document_id: str
    document_version_id: str
    filename: str
    page_start: int
    page_end: int
    char_start: int
    char_end: int
    quote: str


class RelationshipItemOut(BaseModel):
    claim_id: str
    predicate: str
    subject_id: str
    subject_name: str
    subject_type: str
    object_id: str
    object_name: str
    object_type: str
    confidence: float
    summary_text: str
    clause_ref: str | None = None
    effective_date: str | None = None
    expiry_date: str | None = None
    amount_value: float | None = None
    amount_currency: str | None = None
    validation_status: str = "unverified"
    evidence_count: int = 0
    evidences: list[EvidenceLinkOut] = Field(default_factory=list)


class EntityDocumentRefOut(BaseModel):
    document_id: str
    filename: str
    project_id: str
    mention_count: int


class EntityProfileOut(BaseModel):
    entity_id: str
    workspace_id: str
    canonical_name: str
    normalized_name: str
    entity_type: str
    aliases: list[str] = Field(default_factory=list)
    mention_count: int = 0
    document_count: int = 0
    documents: list[EntityDocumentRefOut] = Field(default_factory=list)
    outgoing_relationships: list[RelationshipItemOut] = Field(default_factory=list)
    incoming_relationships: list[RelationshipItemOut] = Field(default_factory=list)
    merge_history: list[dict[str, Any]] = Field(default_factory=list)
