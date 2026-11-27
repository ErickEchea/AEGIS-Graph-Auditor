"""Abstract EmbeddingPort protocol enforcing explicit model versioning and dimensions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class EmbeddingModelInfo:
    provider: str
    model_name: str
    model_version: str
    dimensions: int


class EmbeddingPort(Protocol):
    @property
    def info(self) -> EmbeddingModelInfo: ...

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...
