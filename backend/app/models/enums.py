"""Domain ENUM definitions mirrored identically in PostgreSQL and Pydantic."""

from __future__ import annotations

import enum


class UserRole(enum.StrEnum):
    ADMIN = "admin"
    ANALYST = "analyst"
    VIEWER = "viewer"


ROLE_WEIGHT: dict[UserRole, int] = {
    UserRole.VIEWER: 1,
    UserRole.ANALYST: 2,
    UserRole.ADMIN: 3,
}


class OrganizationStatus(enum.StrEnum):
    ACTIVE = "active"
    SUSPENDED = "suspended"


class ProjectStatus(enum.StrEnum):
    ACTIVE = "active"
    ARCHIVED = "archived"


class DocumentClassification(enum.StrEnum):
    CONTRACT = "contract"
    ADDENDUM = "addendum"
    TECHNICAL_REPORT = "technical_report"
    POLICY = "policy"
    INVOICE = "invoice"
    CORRESPONDENCE = "correspondence"
    OTHER = "other"


class PipelineStatus(enum.StrEnum):
    QUEUED = "QUEUED"
    VALIDATING = "VALIDATING"
    EXTRACTING = "EXTRACTING"
    CHUNKING = "CHUNKING"
    EMBEDDING = "EMBEDDING"
    ENTITY_EXTRACTION = "ENTITY_EXTRACTION"
    ENTITY_RESOLUTION = "ENTITY_RESOLUTION"
    GRAPH_BUILDING = "GRAPH_BUILDING"
    INDEXING = "INDEXING"
    COMPLETED = "COMPLETED"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class MergeCandidateStatus(enum.StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class FindingType(enum.StrEnum):
    CLAUSE_SIMILARITY = "clause_similarity"
    INCONSISTENCY = "inconsistency"
    HIDDEN_RELATIONSHIP = "hidden_relationship"
    TEMPORAL_CONFLICT = "temporal_conflict"


class FindingSeverity(enum.StrEnum):
    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class FindingStatus(enum.StrEnum):
    OPEN = "open"
    REVIEWED = "reviewed"
    CONFIRMED = "confirmed"
    DISMISSED = "dismissed"


class ReportStatus(enum.StrEnum):
    QUEUED = "queued"
    GENERATING = "generating"
    COMPLETED = "completed"
    FAILED = "failed"
