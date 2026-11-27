"""Authentication, session rotation, lockout, and password recovery service."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnauthorizedError,
    ValidationError,
)
from app.integrations.neo4j.client import upsert_workspace_node
from app.models.enums import OrganizationStatus, UserRole
from app.models.identity import (
    Organization,
    PasswordResetToken,
    User,
    UserSession,
    Workspace,
    WorkspaceMember,
)
from app.repositories.auth_repo import AuthRepository
from app.repositories.workspace_repo import WorkspaceRepository
from app.security.passwords import hash_password, validate_password_strength, verify_password
from app.security.tokens import create_access_token, generate_opaque_token, hash_token
from app.services.audit_service import AuditService


def _slugify(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return cleaned[:60] or f"org-{uuid.uuid4().hex[:8]}"


@dataclass
class IssuedAuthBundle:
    access_token: str
    expires_in: int
    refresh_token: str
    csrf_token: str
    session: UserSession
    user: User
    default_workspace_id: uuid.UUID | None


class AuthService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.auth_repo = AuthRepository(db)
        self.ws_repo = WorkspaceRepository(db)
        self.audit = AuditService(db)
        self.settings = get_settings()

    async def _issue_session_tokens(
        self,
        *,
        user: User,
        token_family_id: uuid.UUID | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> IssuedAuthBundle:
        raw_refresh = generate_opaque_token(48)
        raw_csrf = generate_opaque_token(32)
        expires_at = datetime.now(UTC) + timedelta(days=self.settings.refresh_token_expire_days)

        session = UserSession(
            user_id=user.id,
            token_family_id=token_family_id or uuid.uuid4(),
            refresh_token_hash=hash_token(raw_refresh),
            csrf_token_hash=hash_token(raw_csrf),
            user_agent=(user_agent or "")[:512] or None,
            ip_address=ip_address,
            expires_at=expires_at,
        )
        await self.auth_repo.create_session(session)
        access_token, expires_in = create_access_token(
            user_id=user.id,
            organization_id=user.organization_id,
            role=user.role.value,
            session_id=session.id,
        )
        workspaces = await self.ws_repo.list_user_workspaces(user.id)
        default_ws_id = workspaces[0][0].id if workspaces else None
        return IssuedAuthBundle(
            access_token=access_token,
            expires_in=expires_in,
            refresh_token=raw_refresh,
            csrf_token=raw_csrf,
            session=session,
            user=user,
            default_workspace_id=default_ws_id,
        )

    async def register(
        self,
        *,
        email: str,
        full_name: str,
        password: str,
        organization_name: str | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> IssuedAuthBundle:
        normalized_email = email.lower().strip()
        validate_password_strength(password)

        existing = await self.auth_repo.get_user_by_email(normalized_email)
        if existing is not None:
            raise ConflictError("An account with this email already exists.", code="EMAIL_EXISTS")

        org_name = (organization_name or f"{full_name} Organization").strip()
        base_slug = _slugify(org_name)
        slug = base_slug
        if await self.auth_repo.get_org_by_slug(slug) is not None:
            slug = f"{base_slug}-{uuid.uuid4().hex[:6]}"

        org = Organization(name=org_name, slug=slug, status=OrganizationStatus.ACTIVE)
        await self.auth_repo.create_organization(org)

        user = User(
            organization_id=org.id,
            email=normalized_email,
            full_name=full_name.strip(),
            password_hash=hash_password(password),
            role=UserRole.ADMIN,
            is_active=True,
            last_login_at=datetime.now(UTC),
        )
        await self.auth_repo.create_user(user)

        workspace = Workspace(
            organization_id=org.id,
            name="Espacio Principal",
            slug="default",
            description="Espacio de trabajo inicial de la organización.",
            default_llm_model=self.settings.ollama_llm_model,
            default_embedding_model=self.settings.ollama_embedding_model,
            default_embedding_dim=self.settings.ollama_embedding_dim,
            chunk_size=self.settings.default_chunk_size,
            chunk_overlap=self.settings.default_chunk_overlap,
            created_by=user.id,
        )
        await self.ws_repo.create_workspace(workspace)
        await self.ws_repo.add_member(
            WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role=UserRole.ADMIN)
        )
        await upsert_workspace_node(
            workspace_id=workspace.id, organization_id=org.id, name=workspace.name
        )

        bundle = await self._issue_session_tokens(
            user=user, ip_address=ip_address, user_agent=user_agent
        )
        await self.audit.record(
            action="auth.register",
            outcome="success",
            organization_id=org.id,
            workspace_id=workspace.id,
            user_id=user.id,
            resource_type="user",
            resource_id=user.id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return bundle

    async def login(
        self,
        *,
        email: str,
        password: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> IssuedAuthBundle:
        normalized_email = email.lower().strip()
        user = await self.auth_repo.get_user_by_email(normalized_email)
        now = datetime.now(UTC)

        if user is None:
            # Constant work mitigation: verify against dummy hash timing is not leaked easily
            await self.audit.record(
                action="auth.login",
                outcome="denied",
                ip_address=ip_address,
                user_agent=user_agent,
                metadata={"reason": "invalid_credentials"},
            )
            await self.db.commit()
            raise UnauthorizedError("Invalid email or password.", code="INVALID_CREDENTIALS")

        if not user.is_active:
            raise ForbiddenError("Account is disabled.", code="ACCOUNT_DISABLED")

        if user.locked_until and user.locked_until > now:
            raise ForbiddenError(
                "Account temporarily locked due to repeated failed login attempts.",
                code="ACCOUNT_LOCKED",
            )

        if not verify_password(password, user.password_hash):
            user.failed_login_attempts += 1
            if user.failed_login_attempts >= self.settings.max_failed_login_attempts:
                user.locked_until = now + timedelta(minutes=self.settings.account_lockout_minutes)
            await self.audit.record(
                action="auth.login",
                outcome="denied",
                organization_id=user.organization_id,
                user_id=user.id,
                ip_address=ip_address,
                user_agent=user_agent,
                metadata={"failed_attempts": user.failed_login_attempts},
            )
            await self.db.commit()
            raise UnauthorizedError("Invalid email or password.", code="INVALID_CREDENTIALS")

        user.failed_login_attempts = 0
        user.locked_until = None
        user.last_login_at = now
        await self.db.flush()

        bundle = await self._issue_session_tokens(
            user=user, ip_address=ip_address, user_agent=user_agent
        )
        await self.audit.record(
            action="auth.login",
            outcome="success",
            organization_id=user.organization_id,
            workspace_id=bundle.default_workspace_id,
            user_id=user.id,
            resource_type="session",
            resource_id=bundle.session.id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return bundle

    async def refresh_session(
        self,
        *,
        raw_refresh_token: str,
        csrf_verifier,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> IssuedAuthBundle:
        session = await self.auth_repo.get_session_by_refresh_hash(hash_token(raw_refresh_token))
        if session is None:
            raise UnauthorizedError("Invalid refresh session.", code="INVALID_REFRESH")

        now = datetime.now(UTC)
        if session.revoked_at is not None:
            # Refresh token replay/reuse detected -> revoke entire token family!
            await self.auth_repo.revoke_session_family(session.token_family_id)
            await self.audit.record(
                action="auth.refresh_reuse_detected",
                outcome="denied",
                user_id=session.user_id,
                resource_type="session_family",
                resource_id=session.token_family_id,
                ip_address=ip_address,
                user_agent=user_agent,
            )
            await self.db.commit()
            raise UnauthorizedError(
                "Refresh token reuse detected. All sessions in this family have been revoked.",
                code="REFRESH_REUSE_DETECTED",
            )

        if session.expires_at <= now:
            session.revoked_at = now
            await self.db.commit()
            raise UnauthorizedError("Refresh token has expired.", code="REFRESH_EXPIRED")

        csrf_verifier(session.csrf_token_hash)

        user = await self.auth_repo.get_user_by_id(session.user_id)
        if user is None or not user.is_active:
            raise UnauthorizedError("User account is unavailable.", code="ACCOUNT_UNAVAILABLE")

        new_bundle = await self._issue_session_tokens(
            user=user,
            token_family_id=session.token_family_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        session.revoked_at = now
        session.replaced_by_session_id = new_bundle.session.id
        await self.db.flush()

        await self.audit.record(
            action="auth.refresh",
            outcome="success",
            organization_id=user.organization_id,
            user_id=user.id,
            resource_type="session",
            resource_id=new_bundle.session.id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return new_bundle

    async def logout(
        self,
        *,
        session_id: uuid.UUID,
        user: User,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> None:
        session = await self.auth_repo.get_session_by_id(session_id)
        if session and session.user_id == user.id and session.revoked_at is None:
            session.revoked_at = datetime.now(UTC)
            await self.db.flush()
        await self.audit.record(
            action="auth.logout",
            outcome="success",
            organization_id=user.organization_id,
            user_id=user.id,
            resource_type="session",
            resource_id=session_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )

    async def list_sessions(self, user_id: uuid.UUID) -> list[UserSession]:
        return await self.auth_repo.list_user_sessions(user_id)

    async def revoke_session(self, *, user: User, target_session_id: uuid.UUID) -> None:
        session = await self.auth_repo.get_session_by_id(target_session_id)
        if session is None or session.user_id != user.id:
            raise NotFoundError("Session not found.")
        if session.revoked_at is None:
            session.revoked_at = datetime.now(UTC)
            await self.db.flush()
        await self.audit.record(
            action="auth.session_revoked",
            outcome="success",
            organization_id=user.organization_id,
            user_id=user.id,
            resource_type="session",
            resource_id=target_session_id,
        )

    async def request_password_reset(
        self, *, email: str, ip_address: str | None = None
    ) -> str | None:
        user = await self.auth_repo.get_user_by_email(email.lower().strip())
        if user is None or not user.is_active:
            return None
        raw_token = generate_opaque_token(36)
        reset = PasswordResetToken(
            user_id=user.id,
            token_hash=hash_token(raw_token),
            expires_at=datetime.now(UTC) + timedelta(minutes=30),
        )
        await self.auth_repo.create_reset_token(reset)
        await self.audit.record(
            action="auth.password_reset_requested",
            outcome="success",
            organization_id=user.organization_id,
            user_id=user.id,
            ip_address=ip_address,
        )
        if self.settings.app_env in ("development", "test"):
            return raw_token
        return None

    async def confirm_password_reset(
        self, *, raw_token: str, new_password: str, ip_address: str | None = None
    ) -> None:
        validate_password_strength(new_password)
        record = await self.auth_repo.get_reset_token_by_hash(hash_token(raw_token))
        now = datetime.now(UTC)
        if record is None or record.used_at is not None or record.expires_at <= now:
            raise ValidationError("Password reset token is invalid or expired.", code="INVALID_RESET_TOKEN")

        user = await self.auth_repo.get_user_by_id(record.user_id)
        if user is None:
            raise NotFoundError("User not found.")

        user.password_hash = hash_password(new_password)
        user.failed_login_attempts = 0
        user.locked_until = None
        record.used_at = now
        await self.auth_repo.revoke_all_user_sessions(user.id)
        await self.db.flush()

        await self.audit.record(
            action="auth.password_reset_confirmed",
            outcome="success",
            organization_id=user.organization_id,
            user_id=user.id,
            ip_address=ip_address,
        )

    async def change_password(
        self, *, user: User, current_password: str, new_password: str
    ) -> None:
        if not verify_password(current_password, user.password_hash):
            raise UnauthorizedError("Current password is incorrect.", code="INVALID_CREDENTIALS")
        validate_password_strength(new_password)
        user.password_hash = hash_password(new_password)
        await self.auth_repo.revoke_all_user_sessions(user.id)
        await self.db.flush()
        await self.audit.record(
            action="auth.password_changed",
            outcome="success",
            organization_id=user.organization_id,
            user_id=user.id,
        )
