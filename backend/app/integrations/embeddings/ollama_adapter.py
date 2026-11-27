"""Ollama batched embedding adapter with dimension validation, normalization, and model prefixes."""

from __future__ import annotations

import math
from typing import Any

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from app.core.config import get_settings
from app.core.exceptions import ServiceUnavailableError, ValidationError
from app.core.logging import get_logger
from app.integrations.embeddings.base import EmbeddingModelInfo

logger = get_logger(__name__)


def _l2_normalize(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vector))
    if norm <= 0.0:
        return vector
    return [v / norm for v in vector]


class OllamaEmbeddingAdapter:
    def __init__(
        self,
        *,
        base_url: str | None = None,
        model_name: str | None = None,
        expected_dim: int | None = None,
        batch_size: int | None = None,
        timeout_seconds: int | None = None,
    ) -> None:
        settings = get_settings()
        self.base_url = (base_url or settings.ollama_base_url).rstrip("/")
        self.model_name = model_name or settings.ollama_embedding_model
        self.expected_dim = expected_dim or settings.ollama_embedding_dim
        self.batch_size = batch_size or settings.embedding_batch_size
        self.timeout = float(timeout_seconds or settings.ollama_request_timeout_seconds)
        self._model_version: str | None = None

    def _is_nomic(self) -> bool:
        return "nomic-embed" in self.model_name.lower()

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
                    mod = data.get("modified_at") or "local"
                    self._model_version = f"{self.model_name}@{mod}"
                    return self._model_version
        except Exception as exc:
            logger.warning("ollama_embed_show_failed", model=self.model_name, error=str(exc))
        self._model_version = f"{self.model_name}@unknown"
        return self._model_version

    @property
    def info(self) -> EmbeddingModelInfo:
        return EmbeddingModelInfo(
            provider="ollama",
            model_name=self.model_name,
            model_version=self._fetch_model_version(),
            dimensions=self.expected_dim,
        )

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1.5, min=1, max=10),
        retry=retry_if_exception_type((httpx.TimeoutException, httpx.TransportError)),
        reraise=True,
    )
    def _embed_batch(self, inputs: list[str]) -> list[list[float]]:
        payload: dict[str, Any] = {
            "model": self.model_name,
            "input": inputs,
            "truncate": True,
            "options": {"num_ctx": 8192},
        }
        with httpx.Client(timeout=self.timeout) as client:
            resp = client.post(f"{self.base_url}/api/embed", json=payload)
            resp.raise_for_status()
            data = resp.json()
        embeddings = data.get("embeddings")
        if not isinstance(embeddings, list) or len(embeddings) != len(inputs):
            raise ServiceUnavailableError(
                f"Ollama /api/embed returned unexpected batch size for model '{self.model_name}'.",
                code="EMBEDDING_BATCH_MISMATCH",
            )
        normalized: list[list[float]] = []
        for vec in embeddings:
            if not isinstance(vec, list) or len(vec) != self.expected_dim:
                actual = len(vec) if isinstance(vec, list) else -1
                raise ValidationError(
                    f"Embedding dimension mismatch for '{self.model_name}': expected {self.expected_dim}, got {actual}. "
                    "Never mix incompatible embedding models in the same vector index.",
                    code="EMBEDDING_DIM_MISMATCH",
                )
            normalized.append(_l2_normalize([float(x) for x in vec]))
        return normalized

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        prepared = [
            f"search_document: {t}" if self._is_nomic() else t
            for t in texts
        ]
        all_vectors: list[list[float]] = []
        for idx in range(0, len(prepared), self.batch_size):
            batch = prepared[idx : idx + self.batch_size]
            try:
                all_vectors.extend(self._embed_batch(batch))
            except ValidationError:
                raise
            except Exception as exc:
                raise ServiceUnavailableError(
                    f"Ollama embedding batch failed for '{self.model_name}': {type(exc).__name__}",
                    code="OLLAMA_EMBED_UNAVAILABLE",
                ) from exc
        return all_vectors

    def embed_query(self, text: str) -> list[float]:
        prepared = f"search_query: {text}" if self._is_nomic() else text
        vectors = self._embed_batch([prepared])
        return vectors[0]
