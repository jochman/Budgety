"""Provider selection. Business logic never imports a concrete provider."""

from __future__ import annotations

from collections.abc import Callable

from app.llm.base import LLMProvider
from app.llm.openai_compatible import OpenAICompatibleProvider

_override: Callable[[], LLMProvider] | None = None


def get_llm_provider() -> LLMProvider:
    if _override is not None:
        return _override()
    return OpenAICompatibleProvider()


def set_provider_override(factory: Callable[[], LLMProvider] | None) -> None:
    """Used by tests and by the fake provider in local demo mode."""
    global _override
    _override = factory
