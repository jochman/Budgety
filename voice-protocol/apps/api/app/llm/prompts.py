"""Prompt loading and versioning.

Prompts live in version-controlled text files under ``prompts/`` (overridable
with ``PROMPTS_DIR``) so they can be reviewed and rolled forward independently
from route handlers.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.domain.enums import ProtocolTemplateKey

DEFAULT_PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"
_VERSION_RE = re.compile(r"-v(\d+)$")


@dataclass(frozen=True, slots=True)
class PromptTemplate:
    name: str
    version: str
    body: str

    def render(self, **values: object) -> str:
        rendered = self.body
        for key, value in values.items():
            rendered = rendered.replace("{{" + key + "}}", str(value))
        return rendered


def prompts_dir() -> Path:
    override = os.environ.get("PROMPTS_DIR")
    return Path(override) if override else DEFAULT_PROMPTS_DIR


@lru_cache(maxsize=64)
def load_prompt(name: str) -> PromptTemplate:
    """Load ``prompts/<name>.txt``; ``name`` embeds the version (e.g. ``-v1``)."""
    path = prompts_dir() / f"{name}.txt"
    if not path.exists():
        raise FileNotFoundError(f"Prompt template not found: {path}")
    match = _VERSION_RE.search(name)
    version = match.group(0).lstrip("-") if match else "v1"
    return PromptTemplate(name=name, version=version, body=path.read_text(encoding="utf-8"))


TEMPLATE_PROMPTS: dict[ProtocolTemplateKey, str] = {
    ProtocolTemplateKey.GENERAL: "meeting-general-v1",
    ProtocolTemplateKey.ENGINEERING: "meeting-engineering-v1",
    ProtocolTemplateKey.PROJECT_MANAGEMENT: "meeting-project-management-v1",
    ProtocolTemplateKey.CUSTOMER: "meeting-customer-v1",
}

CHUNK_PROMPT = "chunk-map-v1"
REDUCE_PROMPT = "analysis-reduce-v1"
PROTOCOL_PROMPT = "protocol-render-v1"


def template_prompt_name(template_key: str) -> str:
    try:
        key = ProtocolTemplateKey(template_key)
    except ValueError:
        key = ProtocolTemplateKey.GENERAL
    return TEMPLATE_PROMPTS[key]


def clear_cache() -> None:
    load_prompt.cache_clear()
