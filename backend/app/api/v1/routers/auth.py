"""Authentication, token rotation, CSRF cookie management, sessions, and password recovery."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.dependencies.auth import (
    AuthContext,
    get_auth_context,
    get_client_ip,
    rate_limit_login,
)
from app.core.config import get_settings
from app.core.database import get_db
from app.core.exceptions import UnauthorizedError
from app.schemas.auth import (
    AuthResponse,
    ChangePasswordRequest,
    LoginRequest,
    PasswordResetConfirm,
    PasswordResetRequest,
    PasswordResetRequestResponse,
    RegisterRequest,
    SessionOut,
    UserOut,
)
from app.schemas.common import MessageResponse
from app.security.csrf import (
    CSRF_COOKIE_NAME,
    REFRESH_COOKIE_NAME,
    verify_csrf_double_submit,
)
from app.services.auth_service import AuthService, IssuedAuthBundle

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _set_auth_cookies(response: Response, bundle: IssuedAuthBundle) -> None:
    settings = get_settings()
    max_age = settings.refresh_token_expire_days * 86400
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=bundle.refresh_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=max_age,
        path="/api/v1/auth",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=bundle.csrf_token,
        httponly=False,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=max_age,
        path="/",
    )


def _clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(key=REFRESH_COOKIE_NAME, path="/api/v1/auth")
    response.delete_cookie(key=CSRF_COOKIE_NAME, path="/")


def _to_auth_response(bundle: IssuedAuthBundle) -> AuthResponse:
    return AuthResponse(
        access_token=bundle.access_token,
        expires_in=bundle.expires_in,
        csrf_token=bundle.csrf_token,
        user=UserOut.model_validate(bundle.user),
        default_workspace_id=bundle.default_workspace_id,
    )


@router.post(
    "/register",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit_login)],
)
async def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> AuthResponse:
    service = AuthService(db)
    bundle = await service.register(
        email=payload.email,
        full_name=payload.full_name,
        password=payload.password,
        organization_name=payload.organization_name,
        ip_address=get_client_ip(request),
        user_agent=request.headers.get("User-Agent"),
    )
    _set_auth_cookies(response, bundle)
    return _to_auth_response(bundle)


@router.post(
    "/login",
    response_model=AuthResponse,
    dependencies=[Depends(rate_limit_login)],
)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> AuthResponse:
    service = AuthService(db)
    bundle = await service.login(
        email=payload.email,
        password=payload.password,
        ip_address=get_client_ip(request),
        user_agent=request.headers.get("User-Agent"),
    )
    _set_auth_cookies(response, bundle)
    return _to_auth_response(bundle)


@router.post("/refresh", response_model=AuthResponse)
async def refresh_tokens(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> AuthResponse:
    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    if not raw_refresh:
        raise UnauthorizedError("Refresh token cookie is missing.", code="REFRESH_MISSING")

    service = AuthService(db)
    bundle = await service.refresh_session(
        raw_refresh_token=raw_refresh,
        csrf_verifier=lambda expected_hash: verify_csrf_double_submit(request, expected_hash),
        ip_address=get_client_ip(request),
        user_agent=request.headers.get("User-Agent"),
    )
    _set_auth_cookies(response, bundle)
    return _to_auth_response(bundle)


@router.post("/logout", response_model=MessageResponse)
async def logout(
    request: Request,
    response: Response,
    auth: AuthContext = Depends(get_auth_context),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    service = AuthService(db)
    await service.logout(
        session_id=auth.session_id,
        user=auth.user,
        ip_address=get_client_ip(request),
        user_agent=request.headers.get("User-Agent"),
    )
    _clear_auth_cookies(response)
    return MessageResponse(message="Logged out successfully.")


@router.get("/me", response_model=UserOut)
async def get_me(auth: AuthContext = Depends(get_auth_context)) -> UserOut:
    return UserOut.model_validate(auth.user)


@router.get("/sessions", response_model=list[SessionOut])
async def list_sessions(
    auth: AuthContext = Depends(get_auth_context),
    db: AsyncSession = Depends(get_db),
) -> list[SessionOut]:
    service = AuthService(db)
    sessions = await service.list_sessions(auth.user.id)
    return [
        SessionOut(
            id=s.id,
            user_agent=s.user_agent,
            ip_address=s.ip_address,
            expires_at=s.expires_at,
            revoked_at=s.revoked_at,
            created_at=s.created_at,
            is_current=(s.id == auth.session_id),
        )
        for s in sessions
    ]


@router.delete("/sessions/{session_id}", response_model=MessageResponse)
async def revoke_session(
    session_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    service = AuthService(db)
    await service.revoke_session(user=auth.user, target_session_id=session_id)
    return MessageResponse(message="Session revoked successfully.")


@router.post(
    "/password-reset/request",
    response_model=PasswordResetRequestResponse,
    dependencies=[Depends(rate_limit_login)],
)
async def request_password_reset(
    payload: PasswordResetRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> PasswordResetRequestResponse:
    service = AuthService(db)
    dev_token = await service.request_password_reset(
        email=payload.email, ip_address=get_client_ip(request)
    )
    return PasswordResetRequestResponse(
        message="If the account exists, a password recovery token has been issued.",
        dev_reset_token=dev_token,
    )


@router.post("/password-reset/confirm", response_model=MessageResponse)
async def confirm_password_reset(
    payload: PasswordResetConfirm,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    service = AuthService(db)
    await service.confirm_password_reset(
        raw_token=payload.token,
        new_password=payload.new_password,
        ip_address=get_client_ip(request),
    )
    return MessageResponse(message="Password updated successfully. Please sign in again.")


@router.post("/change-password", response_model=MessageResponse)
async def change_password(
    payload: ChangePasswordRequest,
    response: Response,
    auth: AuthContext = Depends(get_auth_context),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    service = AuthService(db)
    await service.change_password(
        user=auth.user,
        current_password=payload.current_password,
        new_password=payload.new_password,
    )
    _clear_auth_cookies(response)
    return MessageResponse(message="Password changed and active sessions revoked.")
