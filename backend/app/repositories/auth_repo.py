"""Auth, user, session, and password-reset repository."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.identity import Organization, PasswordResetToken, User, UserSession


class AuthRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_user_by_id(self, user_id: uuid.UUID) -> User | None:
        res = await self.db.execute(select(User).where(User.id == user_id))
        return res.scalar_one_or_none()

    async def get_user_by_email(self, email: str) -> User | None:
        res = await self.db.execute(select(User).where(User.email == email.lower().strip()))
        return res.scalar_one_or_none()

    async def get_org_by_slug(self, slug: str) -> Organization | None:
        res = await self.db.execute(select(Organization).where(Organization.slug == slug))
        return res.scalar_one_or_none()

    async def create_organization(self, org: Organization) -> Organization:
        self.db.add(org)
        await self.db.flush()
        return org

    async def create_user(self, user: User) -> User:
        self.db.add(user)
        await self.db.flush()
        return user

    async def list_org_users(
        self, organization_id: uuid.UUID, *, page: int, page_size: int, search: str | None = None
    ) -> tuple[list[User], int]:
        stmt = select(User).where(User.organization_id == organization_id)
        if search:
            pattern = f"%{search.strip()}%"
            stmt = stmt.where((User.email.ilike(pattern)) | (User.full_name.ilike(pattern)))
        count_stmt = select(func.count()).select_from(stmt.subquery())
        total = int((await self.db.execute(count_stmt)).scalar() or 0)
        rows = (
            await self.db.execute(
                stmt.order_by(User.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).scalars().all()
        return list(rows), total

    async def create_session(self, session: UserSession) -> UserSession:
        self.db.add(session)
        await self.db.flush()
        return session

    async def get_session_by_id(self, session_id: uuid.UUID) -> UserSession | None:
        res = await self.db.execute(select(UserSession).where(UserSession.id == session_id))
        return res.scalar_one_or_none()

    async def get_session_by_refresh_hash(self, token_hash: str) -> UserSession | None:
        res = await self.db.execute(
            select(UserSession).where(UserSession.refresh_token_hash == token_hash)
        )
        return res.scalar_one_or_none()

    async def list_user_sessions(self, user_id: uuid.UUID) -> list[UserSession]:
        res = await self.db.execute(
            select(UserSession)
            .where(UserSession.user_id == user_id)
            .order_by(UserSession.created_at.desc())
            .limit(30)
        )
        return list(res.scalars().all())

    async def revoke_session_family(self, token_family_id: uuid.UUID) -> int:
        now = datetime.now(UTC)
        res = await self.db.execute(
            update(UserSession)
            .where(
                UserSession.token_family_id == token_family_id,
                UserSession.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        return res.rowcount or 0

    async def revoke_all_user_sessions(self, user_id: uuid.UUID) -> int:
        now = datetime.now(UTC)
        res = await self.db.execute(
            update(UserSession)
            .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        return res.rowcount or 0

    async def create_reset_token(self, reset_token: PasswordResetToken) -> PasswordResetToken:
        self.db.add(reset_token)
        await self.db.flush()
        return reset_token

    async def get_reset_token_by_hash(self, token_hash: str) -> PasswordResetToken | None:
        res = await self.db.execute(
            select(PasswordResetToken).where(PasswordResetToken.token_hash == token_hash)
        )
        return res.scalar_one_or_none()
