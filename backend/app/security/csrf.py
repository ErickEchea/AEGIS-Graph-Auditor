"""CSRF double-submit verification for cookie-backed authentication endpoints."""

from __future__ import annotations

from fastapi import Request

from app.core.exceptions import ForbiddenError
from app.security.tokens import constant_time_compare, hash_token

CSRF_COOKIE_NAME = "aegis_csrf_token"
CSRF_HEADER_NAME = "X-CSRF-Token"
REFRESH_COOKIE_NAME = "aegis_refresh_token"


def verify_csrf_double_submit(request: Request, expected_csrf_hash: str | None = None) -> None:
    cookie_token = request.cookies.get(CSRF_COOKIE_NAME)
    header_token = request.headers.get(CSRF_HEADER_NAME)
    if not cookie_token or not header_token:
        raise ForbiddenError("Missing CSRF protection token.", code="CSRF_MISSING")
    if not constant_time_compare(cookie_token, header_token):
        raise ForbiddenError("CSRF token mismatch.", code="CSRF_MISMATCH")
    if expected_csrf_hash is not None and not constant_time_compare(
        hash_token(header_token), expected_csrf_hash
    ):
        raise ForbiddenError("CSRF token does not match active session.", code="CSRF_INVALID")
