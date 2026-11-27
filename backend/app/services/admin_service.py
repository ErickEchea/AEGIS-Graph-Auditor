"""Administration, audit trail query, system settings, and real dashboard KPI service."""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError
from app.integrations.neo4j.client import get_workspace_graph_stats
from app.models.audit import AuditLog, SystemSetting
from app.models.enums import UserRole
from app.models.identity import User
from app.repositories.audit_repo import AuditRepository
from app.repositories.auth_repo import AuthRepository
from app.schemas.admin import AuditLogOut, DashboardMetricsOut, TimeSeriesPoint
from app.security.passwords import hash_password, validate_password_strength
from app.services.audit_service import AuditService
from app.services.workspace_service import WorkspaceService

GLOBAL_SCOPE_ID = uuid.UUID("00000000-0000-0000-0000-000000000000")


class AdminService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.auth_repo = AuthRepository(db)
        self.audit_repo = AuditRepository(db)
        self.ws_service = WorkspaceService(db)
        self.audit = AuditService(db)

    @staticmethod
    def _require_admin(actor: User) -> None:
        if actor.role != UserRole.ADMIN:
            raise ForbiddenError("Administrator privileges required.")

    async def list_users(
        self, *, actor: User, page: int = 1, page_size: int = 20, search: str | None = None
    ) -> tuple[list[User], int]:
        self._require_admin(actor)
        return await self.auth_repo.list_org_users(
            actor.organization_id, page=page, page_size=page_size, search=search
        )

    async def create_user(
        self, *, actor: User, email: str, full_name: str, password: str, role: UserRole
    ) -> User:
        self._require_admin(actor)
        validate_password_strength(password)
        normalized = email.lower().strip()
        if await self.auth_repo.get_user_by_email(normalized) is not None:
            raise ConflictError("User email already exists.", code="EMAIL_EXISTS")

        user = User(
            organization_id=actor.organization_id,
            email=normalized,
            full_name=full_name.strip(),
            password_hash=hash_password(password),
            role=role,
            is_active=True,
        )
        await self.auth_repo.create_user(user)
        await self.audit.record(
            action="admin.user_created",
            organization_id=actor.organization_id,
            user_id=actor.id,
            resource_type="user",
            resource_id=user.id,
            metadata={"role": role.value},
        )
        return user

    async def update_user(
        self, *, actor: User, target_user_id: uuid.UUID, updates: dict
    ) -> User:
        self._require_admin(actor)
        user = await self.auth_repo.get_user_by_id(target_user_id)
        if user is None or user.organization_id != actor.organization_id:
            raise NotFoundError("User not found.")

        for field, value in updates.items():
            if value is not None and hasattr(user, field):
                setattr(user, field, value)
        if updates.get("is_active") is False:
            await self.auth_repo.revoke_all_user_sessions(user.id)
        await self.db.flush()

        await self.audit.record(
            action="admin.user_updated",
            organization_id=actor.organization_id,
            user_id=actor.id,
            resource_type="user",
            resource_id=user.id,
            metadata=updates,
        )
        return user

    async def list_audit_logs(
        self,
        *,
        actor: User,
        workspace_id: uuid.UUID | None = None,
        action: str | None = None,
        page: int = 1,
        page_size: int = 30,
    ) -> tuple[list[AuditLog], int]:
        self._require_admin(actor)
        return await self.audit_repo.list_audit_logs(
            organization_id=actor.organization_id,
            workspace_id=workspace_id,
            action=action,
            page=page,
            page_size=page_size,
        )

    async def list_settings(self, *, actor: User) -> list[SystemSetting]:
        self._require_admin(actor)
        return await self.audit_repo.list_settings("global", actor.organization_id)

    async def upsert_setting(
        self, *, actor: User, key: str, value: dict
    ) -> SystemSetting:
        self._require_admin(actor)
        setting = await self.audit_repo.upsert_setting(
            scope="global",
            scope_id=actor.organization_id,
            key=key.strip(),
            value_json=value,
            updated_by=actor.id,
        )
        await self.audit.record(
            action="admin.setting_updated",
            organization_id=actor.organization_id,
            user_id=actor.id,
            resource_type="setting",
            resource_id=key,
        )
        return setting

    async def get_dashboard_metrics(
        self, *, workspace_id: uuid.UUID, user: User
    ) -> DashboardMetricsOut:
        await self.ws_service.assert_access(
            workspace_id=workspace_id, user=user, min_role=UserRole.VIEWER
        )
        rel = await self.audit_repo.get_workspace_relational_metrics(workspace_id)
        graph = await get_workspace_graph_stats(workspace_id=workspace_id)
        return DashboardMetricsOut(
            workspace_id=workspace_id,
            documents_processed=rel["documents_processed"],
            documents_pending=rel["documents_pending"],
            documents_failed=rel["documents_failed"],
            documents_total=rel["documents_total"],
            active_projects=rel["active_projects"],
            queries_executed=rel["queries_executed"],
            entities_identified=graph["entities_count"],
            relationships_discovered=graph["claims_count"],
            chunks_indexed=graph["chunks_count"],
            entity_distribution=graph["entity_distribution"],
            document_growth_series=[
                TimeSeriesPoint(**p) for p in rel["document_growth_series"]
            ],
            query_activity_series=[
                TimeSeriesPoint(**p) for p in rel["query_activity_series"]
            ],
            recent_activity=[AuditLogOut.model_validate(x) for x in rel["recent_activity"]],
        )
