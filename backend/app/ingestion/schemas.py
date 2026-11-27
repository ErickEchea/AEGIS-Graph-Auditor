"""Strict Pydantic v2 schemas for document extraction, chunking, NER/RE, and Entity Resolution."""

from __future__ import annotations

import enum
from typing import Any

from pydantic import BaseModel, Field, field_validator


class EntityType(enum.StrEnum):
    PERSON = "PERSON"
    COMPANY = "COMPANY"
    ORGANIZATION = "ORGANIZATION"
    SUPPLIER = "SUPPLIER"
    CLIENT = "CLIENT"
    PROJECT = "PROJECT"
    CONTRACT = "CONTRACT"
    CLAUSE = "CLAUSE"
    DATE = "DATE"
    LOCATION = "LOCATION"
    MONEY_AMOUNT = "MONEY_AMOUNT"
    PRODUCT = "PRODUCT"
    REGULATION = "REGULATION"
    EVENT = "EVENT"
    DEPENDENCY = "DEPENDENCY"
    OBLIGATION = "OBLIGATION"


_VALID_ENTITY_TYPES: set[str] = {e.value for e in EntityType}
_ENTITY_TYPE_SYNONYMS: dict[str, str] = {
    "PERSONA": "PERSON",
    "EMPRESA": "COMPANY",
    "COMPANIA": "COMPANY",
    "COMPAÑIA": "COMPANY",
    "COMPAÑÍA": "COMPANY",
    "ORGANIZACION": "ORGANIZATION",
    "ORGANIZACIÓN": "ORGANIZATION",
    "ENTIDAD": "ORGANIZATION",
    "PROVEEDOR": "SUPPLIER",
    "VENDOR": "SUPPLIER",
    "CONTRACTOR": "SUPPLIER",
    "CONTRATISTA": "SUPPLIER",
    "CLIENTE": "CLIENT",
    "CUSTOMER": "CLIENT",
    "PROYECTO": "PROJECT",
    "CONTRATO": "CONTRACT",
    "ACUERDO": "CONTRACT",
    "ANEXO": "CONTRACT",
    "ADENDA": "CONTRACT",
    "CLAUSULA": "CLAUSE",
    "CLÁUSULA": "CLAUSE",
    "PENALIZACION": "CLAUSE",
    "PENALIZACIÓN": "CLAUSE",
    "PENALTY": "CLAUSE",
    "SANCION": "CLAUSE",
    "SANCIÓN": "CLAUSE",
    "FECHA": "DATE",
    "PLAZO": "DATE",
    "DURATION": "DATE",
    "TIME": "DATE",
    "UBICACION": "LOCATION",
    "UBICACIÓN": "LOCATION",
    "LUGAR": "LOCATION",
    "MONTO": "MONEY_AMOUNT",
    "AMOUNT": "MONEY_AMOUNT",
    "MONEY": "MONEY_AMOUNT",
    "CURRENCY": "MONEY_AMOUNT",
    "PERCENTAGE": "MONEY_AMOUNT",
    "PORCENTAJE": "MONEY_AMOUNT",
    "TARIFA": "MONEY_AMOUNT",
    "PRECIO": "MONEY_AMOUNT",
    "PRODUCTO": "PRODUCT",
    "SERVICIO": "PRODUCT",
    "SERVICE": "PRODUCT",
    "DELIVERABLE": "PRODUCT",
    "ENTREGABLE": "PRODUCT",
    "NORMATIVA": "REGULATION",
    "NORMA": "REGULATION",
    "ESTANDAR": "REGULATION",
    "ESTÁNDAR": "REGULATION",
    "STANDARD": "REGULATION",
    "CERTIFICATION": "REGULATION",
    "CERTIFICACION": "REGULATION",
    "CERTIFICACIÓN": "REGULATION",
    "LEY": "REGULATION",
    "LAW": "REGULATION",
    "EVENTO": "EVENT",
    "AUDITORIA": "EVENT",
    "AUDITORÍA": "EVENT",
    "AUDIT": "EVENT",
    "DEPENDENCIA": "DEPENDENCY",
    "OBLIGACION": "OBLIGATION",
    "OBLIGACIÓN": "OBLIGATION",
    "CONFIDENTIALITY": "OBLIGATION",
    "CONFIDENCIALIDAD": "OBLIGATION",
}


def _normalize_entity_type(raw: Any, *, default: str | None = None) -> str | None:
    key = str(raw or "").strip().upper().replace(" ", "_")
    if key in _VALID_ENTITY_TYPES:
        return key
    mapped = _ENTITY_TYPE_SYNONYMS.get(key)
    if mapped:
        return mapped
    return default


class ExtractedBlock(BaseModel):
    block_type: str = "paragraph"  # heading | clause | paragraph | table | list
    text: str
    page_number: int
    char_start: int = 0
    char_end: int = 0
    section_title: str | None = None


class ExtractedPage(BaseModel):
    page_number: int
    raw_text: str
    blocks: list[ExtractedBlock] = Field(default_factory=list)
    readable: bool = True
    ocr_used: bool = False
    unreadable_reason: str | None = None


class ExtractedDocument(BaseModel):
    extension: str
    page_count: int
    unreadable_pages_count: int = 0
    ocr_applied: bool = False
    pages: list[ExtractedPage] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class DocumentChunk(BaseModel):
    chunk_id: str
    document_id: str
    document_version_id: str
    workspace_id: str
    project_id: str
    document_filename: str
    chunk_index: int
    page_start: int
    page_end: int
    char_start: int
    char_end: int
    section_title: str = ""
    section_type: str = "paragraph"
    text: str
    text_hash: str
    embedding: list[float] | None = None
    embedding_model: str | None = None
    embedding_model_version: str | None = None
    embedding_dim: int | None = None


# --- Strict JSON Schemas enforced on Ollama LLM output ---


class LLMExtractedEntity(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    entity_type: EntityType
    aliases: list[str] = Field(default_factory=list, max_length=5)


class LLMExtractedClaim(BaseModel):
    subject: str = Field(..., min_length=1, max_length=200)
    subject_type: EntityType
    predicate: str = Field(..., min_length=2, max_length=80)
    object: str = Field(..., min_length=1, max_length=200)
    object_type: EntityType
    confidence: float = Field(..., ge=0.0, le=1.0)
    quote: str = Field(..., min_length=5, max_length=600)
    summary_text: str = Field(default="", max_length=400)
    clause_ref: str | None = Field(default=None, max_length=120)
    effective_date: str | None = Field(default=None, max_length=40)
    expiry_date: str | None = Field(default=None, max_length=40)
    amount_value: float | None = Field(default=None)
    amount_currency: str | None = Field(default=None, max_length=16)


class ChunkExtractionSchema(BaseModel):
    entities: list[LLMExtractedEntity] = Field(default_factory=list, max_length=30)
    claims: list[LLMExtractedClaim] = Field(default_factory=list, max_length=20)

    @field_validator("entities", mode="before")
    @classmethod
    def _filter_valid_entities(cls, value: Any) -> list[Any]:
        if not isinstance(value, list):
            return []
        kept: list[Any] = []
        for item in value:
            if isinstance(item, LLMExtractedEntity):
                kept.append(item)
                continue
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            etype = _normalize_entity_type(item.get("entity_type"))
            if name and etype:
                kept.append({**item, "name": name[:200], "entity_type": etype})
        return kept[:30]

    @field_validator("claims", mode="before")
    @classmethod
    def _filter_valid_claims(cls, value: Any) -> list[Any]:
        if not isinstance(value, list):
            return []
        kept: list[Any] = []
        for item in value:
            if isinstance(item, LLMExtractedClaim):
                kept.append(item)
                continue
            if not isinstance(item, dict):
                continue
            subj = str(item.get("subject") or "").strip()
            obj = str(item.get("object") or "").strip()
            pred = str(item.get("predicate") or "").strip()
            quote = str(item.get("quote") or "").strip()
            stype = _normalize_entity_type(item.get("subject_type"), default="ORGANIZATION")
            otype = _normalize_entity_type(item.get("object_type"), default="OBLIGATION")
            if not (subj and obj and len(pred) >= 2 and len(quote) >= 5):
                continue
            if not stype or not otype:
                continue
            conf = item.get("confidence", 0.8)
            try:
                conf_f = max(0.0, min(1.0, float(conf)))
            except (TypeError, ValueError):
                conf_f = 0.8
            amt = item.get("amount_value")
            if amt is not None:
                try:
                    amt = float(amt)
                except (TypeError, ValueError):
                    amt = None
            kept.append(
                {
                    **item,
                    "subject": subj[:200],
                    "object": obj[:200],
                    "predicate": pred[:80],
                    "quote": quote[:600],
                    "subject_type": stype,
                    "object_type": otype,
                    "confidence": conf_f,
                    "amount_value": amt,
                    "summary_text": str(item.get("summary_text") or "")[:400],
                }
            )
        return kept[:20]


# --- Verified & Resolved Graph Artifacts ---


class VerifiedMention(BaseModel):
    chunk_id: str
    surface_form: str
    entity_type: EntityType
    aliases: list[str] = Field(default_factory=list)
    char_start: int
    char_end: int
    confidence: float = 0.9


class VerifiedClaim(BaseModel):
    chunk_id: str
    document_id: str
    document_version_id: str
    page_start: int
    page_end: int
    subject_surface: str
    subject_type: EntityType
    predicate: str
    object_surface: str
    object_type: EntityType
    confidence: float
    quote: str
    char_start: int
    char_end: int
    verified_alignment: float
    summary_text: str
    clause_ref: str | None = None
    effective_date: str | None = None
    expiry_date: str | None = None
    amount_value: float | None = None
    amount_currency: str | None = None


class ResolvedEntity(BaseModel):
    entity_id: str
    workspace_id: str
    canonical_name: str
    normalized_name: str
    entity_type: EntityType
    aliases: list[str] = Field(default_factory=list)
    is_new: bool = True
    name_embedding: list[float] | None = None


class MergeCandidateProposal(BaseModel):
    source_entity_id: str
    target_entity_id: str
    source_name: str
    target_name: str
    entity_type: str
    similarity_score: float
    match_reason: str


class GraphValidationReport(BaseModel):
    valid: bool
    chunks_verified: int
    entities_verified: int
    claims_verified: int
    issues: list[str] = Field(default_factory=list)
