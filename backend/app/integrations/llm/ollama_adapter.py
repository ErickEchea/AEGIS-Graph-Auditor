"""Ollama local LLM adapter with strict JSON Schema structured outputs and retries."""

from __future__ import annotations

import json
import re
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from app.core.config import get_settings
from app.core.exceptions import ServiceUnavailableError
from app.core.logging import get_logger
from app.integrations.llm.base import ModelIdentity

logger = get_logger(__name__)
TModel = TypeVar("TModel", bound=BaseModel)

_JSON_BLOCK_RE = re.compile(r"\{.*\}", re.DOTALL)
_GBNF_UNSAFE_SCHEMA_KEYS = {
    "minLength",
    "maxLength",
    "minItems",
    "maxItems",
    "minimum",
    "maximum",
    "exclusiveMinimum",
    "exclusiveMaximum",
    "title",
    "default",
}


def _sanitize_schema_for_ollama_gbnf(node: Any) -> Any:
    """Strips range/length quantifiers that overflow llama.cpp GBNF grammar compiler.

    Pydantic still validates all exact length, item-count, and numeric bounds after parsing.
    """
    if isinstance(node, dict):
        return {
            k: _sanitize_schema_for_ollama_gbnf(v)
            for k, v in node.items()
            if k not in _GBNF_UNSAFE_SCHEMA_KEYS
        }
    if isinstance(node, list):
        return [_sanitize_schema_for_ollama_gbnf(item) for item in node]
    return node


def _strip_json_wrapper(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    if not text.startswith("{"):
        match = _JSON_BLOCK_RE.search(text)
        if match:
            return match.group(0)
    return text


class OllamaLLMAdapter:
    def __init__(
        self,
        *,
        base_url: str | None = None,
        model_name: str | None = None,
        timeout_seconds: int | None = None,
    ) -> None:
        settings = get_settings()
        self.base_url = (base_url or settings.ollama_base_url).rstrip("/")
        self.model_name = model_name or settings.ollama_llm_model
        self.timeout = float(timeout_seconds or settings.ollama_request_timeout_seconds)
        self._model_version: str | None = None

    def _fetch_model_version(self) -> str:
        if self._model_version is not None:
            return self._model_version
        try:
            with httpx.Client(timeout=10.0) as client:
                resp = client.post(
                    f"{self.base_url}/api/show",
                    json={"name": self.model_name},
                )
                if resp.status_code == 200:
                    data = resp.json()
                    details = data.get("details") or {}
                    digest = (
                        data.get("modified_at")
                        or details.get("quantization_level")
                        or "local"
                    )
                    self._model_version = f"{self.model_name}@{digest}"
                    return self._model_version
        except Exception as exc:
            logger.warning("ollama_show_failed", model=self.model_name, error=str(exc))
        self._model_version = f"{self.model_name}@unknown"
        return self._model_version

    @property
    def identity(self) -> ModelIdentity:
        return ModelIdentity(
            provider="ollama",
            model_name=self.model_name,
            model_version=self._fetch_model_version(),
        )

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1.5, min=1, max=12),
        retry=retry_if_exception_type((httpx.TimeoutException, httpx.TransportError)),
        reraise=True,
    )
    def _chat_request(self, payload: dict[str, Any]) -> dict[str, Any]:
        with httpx.Client(timeout=self.timeout) as client:
            resp = client.post(f"{self.base_url}/api/chat", json=payload)
            resp.raise_for_status()
            return resp.json()

    def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_schema: type[TModel],
        temperature: float = 0.0,
    ) -> TModel:
        schema = _sanitize_schema_for_ollama_gbnf(response_schema.model_json_schema())
        schema_str = json.dumps(schema, ensure_ascii=False)
        full_system = (
            f"{system_prompt}\n\n"
            "OUTPUT FORMAT REQUIREMENT: Respond strictly with a single valid JSON object "
            f"conforming to this JSON Schema (no markdown fences, no commentary):\n{schema_str}"
        )
        payload: dict[str, Any] = {
            "model": self.model_name,
            "stream": False,
            "format": "json",
            "options": {
                "temperature": temperature,
                "num_ctx": 4096,
                "num_predict": 1200,
            },
            "messages": [
                {"role": "system", "content": full_system},
                {"role": "user", "content": user_prompt},
            ],
        }
        # Disable hidden chain-of-thought for qwen3 models during structured extraction
        if self.model_name.lower().startswith("qwen3"):
            payload["think"] = False

        try:
            data = self._chat_request(payload)
        except Exception as exc:
            raise ServiceUnavailableError(
                f"Ollama LLM request failed for model '{self.model_name}': {type(exc).__name__}",
                code="OLLAMA_LLM_UNAVAILABLE",
            ) from exc

        raw_content = (data.get("message") or {}).get("content") or ""
        cleaned = _strip_json_wrapper(raw_content)
        try:
            parsed = json.loads(cleaned)
            return response_schema.model_validate(parsed)
        except Exception as exc:
            logger.warning(
                "ollama_structured_parse_retry",
                model=self.model_name,
                error=str(exc),
            )
            payload["messages"].append({"role": "assistant", "content": raw_content[:1200]})
            payload["messages"].append(
                {
                    "role": "user",
                    "content": (
                        f"Validation error: {str(exc)[:300]}. "
                        "Fix your response and return ONLY a single valid JSON object matching the required schema."
                    ),
                }
            )
            retry_data = self._chat_request(payload)
            retry_clean = _strip_json_wrapper(
                (retry_data.get("message") or {}).get("content") or "{}"
            )
            return response_schema.model_validate_json(retry_clean)

    def generate_text(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.1,
    ) -> str:
        payload: dict[str, Any] = {
            "model": self.model_name,
            "stream": False,
            "options": {
                "temperature": temperature,
                "num_ctx": 4096,
                "num_predict": 1200,
            },
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if self.model_name.lower().startswith("qwen3"):
            payload["think"] = False
        try:
            data = self._chat_request(payload)
        except Exception as exc:
            raise ServiceUnavailableError(
                f"Ollama LLM text generation failed: {type(exc).__name__}",
                code="OLLAMA_LLM_UNAVAILABLE",
            ) from exc
        return str((data.get("message") or {}).get("content") or "").strip()
