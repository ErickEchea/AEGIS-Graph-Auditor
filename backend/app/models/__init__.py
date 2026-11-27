"""Exports all ORM models so SQLAlchemy and Alembic register every table."""

from app.core.database import Base
from app.models.audit import AuditFinding, AuditLog, Report, SystemSetting
from app.models.documents import (
    Document,
    DocumentVersion,
    IngestionJob,
    IngestionJobEvent,
    Project,
)
from app.models.enums import (
    DocumentClassification,
    FindingSeverity,
    FindingStatus,
    FindingType,
    MergeCandidateStatus,
    OrganizationStatus,
    PipelineStatus,
    ProjectStatus,
    ReportStatus,
    UserRole,
)
from app.models.identity import (
    Organization,
    PasswordResetToken,
    User,
    UserSession,
    Workspace,
    WorkspaceMember,
)
from app.models.knowledge import (
    EntityMergeCandidate,
    EntityMergeHistory,
    QueryCitation,
    QueryRun,
    QuerySession,
)

__all__ = [
    "Base",
    "Organization",
    "User",
    "UserSession",
    "PasswordResetToken",
    "Workspace",
    "WorkspaceMember",
    "Project",
    "Document",
    "DocumentVersion",
    "IngestionJob",
    "IngestionJobEvent",
    "EntityMergeCandidate",
    "EntityMergeHistory",
    "QuerySession",
    "QueryRun",
    "QueryCitation",
    "AuditFinding",
    "Report",
    "AuditLog",
    "SystemSetting",
    "UserRole",
    "OrganizationStatus",
    "ProjectStatus",
    "DocumentClassification",
    "PipelineStatus",
    "MergeCandidateStatus",
    "FindingType",
    "FindingSeverity",
    "FindingStatus",
    "ReportStatus",
]
