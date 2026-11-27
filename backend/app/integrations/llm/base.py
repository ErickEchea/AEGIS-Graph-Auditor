"""Abstract LLM port so providers can be swapped without modifying core logic."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, TypeVar

from pydantic import BaseModel

TModel = TypeVar("TModel", bound=BaseModel)


@dataclass(frozen=True)
class ModelIdentity:
    provider: str
    model_name: str
    model_version: str


class LLMPort(Protocol):
    @property
    def identity(self) -> ModelIdentity: ...

    def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_schema: type[TModel],
        temperature: float = 0.0,
    ) -> TModel: ...

    def generate_text(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.1,
    ) -> str: ...
