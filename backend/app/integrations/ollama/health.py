"""Ollama health and installed model inventory check."""

from __future__ import annotations

from typing import Any

import httpx

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)


async def check_ollama_health() -> dict[str, Any]:
    settings = get_settings()
    base = settings.ollama_base_url.rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            tags_resp = await client.get(f"{base}/api/tags")
            tags_resp.raise_for_status()
            models = [m.get("name", "") for m in tags_resp.json().get("models", [])]
            return {
                "status": "up",
                "base_url": base,
                "configured_llm": settings.ollama_llm_model,
                "configured_embedding": settings.ollama_embedding_model,
                "models_count": len(models),
                "models": models,
            }
    except Exception as exc:
        logger.warning("ollama_health_check_failed", base_url=base, error=str(exc))
        return {
            "status": "down",
            "base_url": base,
            "configured_llm": settings.ollama_llm_model,
            "configured_embedding": settings.ollama_embedding_model,
            "error": type(exc).__name__,
        }
