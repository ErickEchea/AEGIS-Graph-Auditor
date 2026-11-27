"""Authentication, active session verification, and rate-limiting FastAPI dependencies."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.integrations.redis_client import get_redis_client
from app.models.identity import User
from app.repositories.auth_repo import AuthRepository
from app.security.rate_limit import enforce_rate_limit
from app.security.tokens import decode_access_token

_bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthContext:
    user: User
    session_id: uuid.UUID


def get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


async def get_auth_context(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> AuthContext:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthorizedError("Authentication credentials were not provided.", code="AUTH_REQUIRED")

    payload = decode_access_token(credentials.credentials)
    try:
        user_id = uuid.UUID(payload["sub"])
        session_id = uuid.UUID(payload["sid"])
    except (KeyError, ValueError) as exc:
        raise UnauthorizedError("Malformed authentication token.", code="INVALID_TOKEN") from exc

    repo = AuthRepository(db)
    session = await repo.get_session_by_id(session_id)
    now = datetime.now(UTC)
    if (
        session is None
        or session.user_id != user_id
        or session.revoked_at is not None
        or session.expires_at <= now
    ):
        raise UnauthorizedError("Session is no longer active.", code="SESSION_REVOKED")

    user = await repo.get_user_by_id(user_id)
    if user is None:
        raise UnauthorizedError("Authenticated user not found.", code="USER_NOT_FOUND")
    if not user.is_active:
        raise ForbiddenError("Account is disabled.", code="ACCOUNT_DISABLED")

    return AuthContext(user=user, session_id=session_id)


async def get_current_user(auth: AuthContext = Depends(get_auth_context)) -> User:
    return auth.user


async def rate_limit_login(request: Request) -> None:
    settings = get_settings()
    await enforce_rate_limit(
        get_redis_client(),
        key_prefix="login",
        identifier=get_client_ip(request),
        limit=settings.rate_limit_login_per_minute,
        window_seconds=60,
    )


async def rate_limit_api(request: Request) -> None:
    settings = get_settings()
    await enforce_rate_limit(
        get_redis_client(),
        key_prefix="api",
        identifier=get_client_ip(request),
        limit=settings.rate_limit_api_per_minute,
        window_seconds=60,
    )
