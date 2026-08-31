"""OpenAI-compatible chat completions provider.

Works with OpenAI, Azure OpenAI, LM Studio, vLLM and Ollama's OpenAI adapter.
Structured output uses ``response_format=json_schema`` when the server supports
it and transparently degrades to ``json_object`` and then to prompt-only JSON.
"""

from __future__ import annotations

import json
import re
from typing import Any

import httpx
from pydantic import BaseModel, ValidationError

from app.core.config import settings
from app.core.errors import LLMOutputError
from app.core.logging import get_logger
from app.core.metrics import llm_requests_total, llm_tokens_total
from app.llm.base import (
    LLMProvider,
    LLMUsage,
    ModelT,
    StructuredResult,
    TextResult,
    usage_from_payload,
)

logger = get_logger(__name__)

_JSON_BLOCK = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)


class OpenAICompatibleProvider(LLMProvider):
    name = "openai-compatible"

    def __init__(
        self,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
        api_style: str | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.base_url = (base_url or settings.llm_base_url).rstrip("/")
        self.api_key = api_key or settings.llm_api_key
        self.model = model or settings.llm_model
        self.timeout = timeout or settings.llm_timeout
        self.max_retries = max_retries if max_retries is not None else settings.llm_max_retries
        self.api_style = api_style or settings.llm_api_style
        self._client = client
        self.name = "azure-openai" if self.api_style == "azure" else "openai-compatible"

    # --- transport ---------------------------------------------------------
    @property
    def client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=self.timeout)
        return self._client

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    def _endpoint(self) -> str:
        if self.api_style == "azure":
            return (
                f"{self.base_url}/openai/deployments/{self.model}/chat/completions"
                f"?api-version={settings.azure_openai_api_version}"
            )
        return f"{self.base_url}/chat/completions"

    def _headers(self) -> dict[str, str]:
        if self.api_style == "azure":
            return {"api-key": self.api_key, "content-type": "application/json"}
        return {"authorization": f"Bearer {self.api_key}", "content-type": "application/json"}

    async def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        response = await self.client.post(
            self._endpoint(), headers=self._headers(), json=payload
        )
        if response.status_code >= 400:
            llm_requests_total.labels(model=self.model, outcome="http_error").inc()
            raise LLMOutputError(
                "The analysis model is currently unavailable.",
                internal_detail=f"status={response.status_code} body={response.text[:800]}",
            )
        llm_requests_total.labels(model=self.model, outcome="ok").inc()
        return response.json()

    def _record_usage(self, usage: LLMUsage) -> None:
        llm_tokens_total.labels(model=self.model, direction="input").inc(usage.input_tokens)
        llm_tokens_total.labels(model=self.model, direction="output").inc(usage.output_tokens)

    # --- API ---------------------------------------------------------------
    async def generate_text(
        self,
        *,
        system: str,
        user: str,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> TextResult:
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": settings.llm_temperature if temperature is None else temperature,
            "max_tokens": max_tokens or settings.llm_max_output_tokens,
        }
        data = await self._post(payload)
        usage = usage_from_payload(data.get("usage"))
        self._record_usage(usage)
        content = _first_message(data)
        return TextResult(text=content, usage=usage, model=self.model, provider=self.name)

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
        json_schema = _strict_schema(schema)
        total_usage = LLMUsage()
        messages: list[dict[str, str]] = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]
        response_format_modes = ["json_schema", "json_object", None]
        mode_index = 0
        last_error: str = ""

        for attempt in range(1, self.max_retries + 1):
            payload: dict[str, Any] = {
                "model": self.model,
                "messages": messages,
                "temperature": settings.llm_temperature if temperature is None else temperature,
                "max_tokens": max_tokens or settings.llm_max_output_tokens,
            }
            mode = response_format_modes[min(mode_index, len(response_format_modes) - 1)]
            if mode == "json_schema":
                payload["response_format"] = {
                    "type": "json_schema",
                    "json_schema": {"name": schema_name, "schema": json_schema, "strict": False},
                }
            elif mode == "json_object":
                payload["response_format"] = {"type": "json_object"}

            try:
                data = await self._post(payload)
            except LLMOutputError as exc:
                # Some servers reject json_schema outright; step down a mode.
                if mode is not None and mode_index < len(response_format_modes) - 1:
                    mode_index += 1
                    last_error = exc.internal_detail or exc.message
                    continue
                raise

            usage = usage_from_payload(data.get("usage"))
            total_usage = total_usage + usage
            self._record_usage(usage)
            content = _first_message(data)

            try:
                parsed = schema.model_validate(_loads(content))
            except (ValidationError, ValueError, json.JSONDecodeError) as exc:
                last_error = str(exc)[:1500]
                logger.warning(
                    "llm.invalid_structured_output",
                    attempt=attempt,
                    model=self.model,
                    error=last_error[:300],
                )
                llm_requests_total.labels(model=self.model, outcome="invalid_json").inc()
                if attempt >= self.max_retries:
                    break
                messages = [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                    {"role": "assistant", "content": content[:6000]},
                    {
                        "role": "user",
                        "content": (
                            "Your previous reply did not satisfy the required JSON schema.\n"
                            f"Validation errors:\n{last_error}\n\n"
                            "Reply again with ONLY a valid JSON document matching this schema:\n"
                            f"{json.dumps(json_schema)}"
                        ),
                    },
                ]
                continue

            return StructuredResult(
                data=parsed,
                usage=total_usage,
                model=self.model,
                provider=self.name,
                attempts=attempt,
            )

        raise LLMOutputError(
            "The analysis model returned an unusable response.",
            internal_detail=f"schema={schema_name} last_error={last_error}",
        )


def _first_message(data: dict[str, Any]) -> str:
    choices = data.get("choices") or []
    if not choices:
        raise LLMOutputError(
            "The analysis model returned an empty response.",
            internal_detail=f"payload keys={list(data)}",
        )
    message = choices[0].get("message") or {}
    content = message.get("content")
    if isinstance(content, list):  # some servers return content parts
        content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
    return content or ""


def _loads(content: str) -> Any:
    text = (content or "").strip()
    if not text:
        raise ValueError("empty model response")
    match = _JSON_BLOCK.search(text)
    if match:
        text = match.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = min((i for i in (text.find("{"), text.find("[")) if i != -1), default=-1)
        end = max(text.rfind("}"), text.rfind("]"))
        if start == -1 or end <= start:
            raise
        return json.loads(text[start : end + 1])


def _strict_schema(schema: type[BaseModel]) -> dict[str, Any]:
    return schema.model_json_schema()
