"""HTTP middleware: correlation ID propagation, timing, and defensive security headers."""

from __future__ import annotations

import time
import uuid

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

from app.core.logging import correlation_id_ctx, get_logger

logger = get_logger(__name__)


class SecurityAndObservabilityMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        incoming_cid = request.headers.get("X-Correlation-ID", "").strip()
        try:
            cid = str(uuid.UUID(incoming_cid)) if incoming_cid else str(uuid.uuid4())
        except ValueError:
            cid = str(uuid.uuid4())

        token = correlation_id_ctx.set(cid)
        request.state.correlation_id = cid
        start = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            correlation_id_ctx.reset(token)

        response.headers["X-Correlation-ID"] = cid
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        if request.url.path.startswith("/api/v1/auth"):
            response.headers["Cache-Control"] = "no-store"
            response.headers["Pragma"] = "no-cache"

        logger.info(
            "http_request",
            method=request.method,
            path=request.url.path,
            status_code=response.status_code,
            duration_ms=duration_ms,
            correlation_id=cid,
        )
        return response
