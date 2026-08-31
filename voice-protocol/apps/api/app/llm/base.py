"""LLM provider abstraction.

Meeting analysis depends only on this interface, so swapping OpenAI for a local
LM Studio / vLLM / Ollama endpoint is configuration, not code.
"""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, TypeVar

from pydantic import BaseModel

ModelT = TypeVar("ModelT", bound=BaseModel)


@dataclass(slots=True)
class LLMUsage:
    input_tokens: int = 0
    output_tokens: int = 0

    def __add__(self, other: LLMUsage) -> LLMUsage:
        return LLMUsage(
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
        )


@dataclass(slots=True)
class StructuredResult:
    data: BaseModel
    usage: LLMUsage = field(default_factory=LLMUsage)
    model: str = ""
    provider: str = ""
    attempts: int = 1


@dataclass(slots=True)
class TextResult:
    text: str
    usage: LLMUsage = field(default_factory=LLMUsage)
    model: str = ""
    provider: str = ""


class LLMProvider(ABC):
    """Minimal surface required by the analysis pipeline."""

    name: str = "abstract"
    model: str = ""

    @abstractmethod
    async def generate_structured(
        self,
        *,
        system: str,
        user: str,
        schema: type[ModelT],
        schema_name: str = "response",
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> StructuredResult:
        """Return an instance of ``schema`` validated from the model output."""

    @abstractmethod
    async def generate_text(
        self,
        *,
        system: str,
        user: str,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> TextResult:
        """Return free-form text (used for protocol prose rendering)."""

    async def aclose(self) -> None:  # pragma: no cover - default no-op
        return None


def estimate_tokens(text: str) -> int:
    """Provider-agnostic token estimate (~4 characters per token, word floor).

    Good enough for budgeting chunk sizes without pulling a tokenizer into every
    worker image.
    """
    if not text:
        return 0
    chars = len(text)
    words = len(text.split())
    return max(1, int(math.ceil(max(chars / 4.0, words * 0.75))))


def usage_from_payload(payload: dict[str, Any] | None) -> LLMUsage:
    if not payload:
        return LLMUsage()
    return LLMUsage(
        input_tokens=int(payload.get("prompt_tokens") or payload.get("input_tokens") or 0),
        output_tokens=int(payload.get("completion_tokens") or payload.get("output_tokens") or 0),
    )
