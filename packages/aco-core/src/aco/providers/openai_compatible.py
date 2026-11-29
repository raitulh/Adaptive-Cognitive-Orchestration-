from __future__ import annotations

import json
from collections.abc import AsyncIterator, Sequence
from typing import Any

import httpx

from aco.errors import PermanentProviderError, TransientProviderError
from aco.models import LLMMessage, LLMResponse, ProviderPricing, ToolCall
from aco.providers.base import ModelProvider
from aco.security.redaction import redact_string


class OpenAICompatibleProvider(ModelProvider):
    """Adapter for APIs implementing the OpenAI Chat Completions wire format."""

    pricing_table = {
        "gpt-4o": ProviderPricing(input_per_1m_usd=2.5, output_per_1m_usd=10.0),
        "gpt-4o-mini": ProviderPricing(input_per_1m_usd=0.15, output_per_1m_usd=0.60),
        "gpt-4.1-mini": ProviderPricing(input_per_1m_usd=0.40, output_per_1m_usd=1.60),
    }

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://api.openai.com/v1",
        timeout: float = 60.0,
        max_retries: int = 2,
    ) -> None:
        if not api_key:
            raise ValueError("api_key is required")
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_retries = max_retries

    @staticmethod
    def _serialize_messages(messages: Sequence[LLMMessage]) -> list[dict[str, Any]]:
        serialized: list[dict[str, Any]] = []
        for message in messages:
            item: dict[str, Any] = {"role": message.role}
            if message.content is not None:
                item["content"] = message.content
            if message.tool_call_id:
                item["tool_call_id"] = message.tool_call_id
            if message.tool_calls:
                item["tool_calls"] = [
                    {
                        "id": call.id,
                        "type": "function",
                        "function": {"name": call.name, "arguments": json.dumps(call.arguments)},
                    }
                    for call in message.tool_calls
                ]
            serialized.append(item)
        return serialized

    async def generate(
        self,
        *,
        model: str,
        messages: Sequence[LLMMessage],
        temperature: float = 0.2,
        tools: list[dict[str, Any]] | None = None,
        response_schema: dict[str, Any] | None = None,
    ) -> LLMResponse:
        payload: dict[str, Any] = {
            "model": model,
            "temperature": temperature,
            "messages": self._serialize_messages(messages),
        }
        if tools:
            payload["tools"] = tools
        if response_schema:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "aco_output", "schema": response_schema},
            }

        async def _call() -> LLMResponse:
            try:
                async with httpx.AsyncClient(timeout=self.timeout) as client:
                    response = await client.post(
                        f"{self.base_url}/chat/completions",
                        headers={"Authorization": f"Bearer {self.api_key}"},
                        json=payload,
                    )
                    if response.status_code >= 400:
                        raise self.classify_http_error(response.status_code, redact_string(response.text[:300]))
                    data = response.json()
                choice = data["choices"][0]["message"]
                calls = []
                for item in choice.get("tool_calls") or []:
                    raw_args = item.get("function", {}).get("arguments") or "{}"
                    calls.append(ToolCall(
                        id=item.get("id", ""),
                        name=item["function"]["name"],
                        arguments=json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args),
                    ))
                usage = data.get("usage") or {}
                in_tok = usage.get("prompt_tokens")
                out_tok = usage.get("completion_tokens")
                return LLMResponse(
                    content=choice.get("content") or "",
                    tool_calls=calls,
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    estimated_cost_usd=self.estimate_cost(model, in_tok, out_tok),
                    provider_request_id=data.get("id"),
                    model=model,
                )
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                raise TransientProviderError(f"Provider transport error: {type(exc).__name__}") from exc
            except (KeyError, ValueError, TypeError) as exc:
                raise PermanentProviderError(f"Malformed provider response: {exc}") from exc

        return await self.with_retries(_call, max_retries=self.max_retries)

    async def stream(
        self,
        *,
        model: str,
        messages: Sequence[LLMMessage],
        temperature: float = 0.2,
        tools: list[dict[str, Any]] | None = None,
    ) -> AsyncIterator[str]:
        payload: dict[str, Any] = {
            "model": model,
            "temperature": temperature,
            "messages": self._serialize_messages(messages),
            "stream": True,
        }
        if tools:
            payload["tools"] = tools
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                async with client.stream(
                    "POST",
                    f"{self.base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    json=payload,
                ) as response:
                    if response.status_code >= 400:
                        body = await response.aread()
                        raise self.classify_http_error(response.status_code, redact_string(body.decode("utf-8", "ignore")[:300]))
                    async for line in response.aiter_lines():
                        if not line.startswith("data: "):
                            continue
                        chunk = line[6:].strip()
                        if chunk == "[DONE]":
                            break
                        data = json.loads(chunk)
                        delta = data.get("choices", [{}])[0].get("delta", {}).get("content")
                        if delta:
                            yield delta
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise TransientProviderError(f"Stream transport error: {type(exc).__name__}") from exc

    async def embed(self, texts: list[str], *, model: str | None = None) -> list[list[float]]:
        embed_model = model or "text-embedding-3-small"
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(
                    f"{self.base_url}/embeddings",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    json={"model": embed_model, "input": texts},
                )
                if response.status_code >= 400:
                    raise self.classify_http_error(response.status_code, redact_string(response.text[:300]))
                data = response.json()
                return [item["embedding"] for item in data["data"]]
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise TransientProviderError(f"Embedding transport error: {type(exc).__name__}") from exc

    async def health_check(self) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=min(10.0, self.timeout)) as client:
                response = await client.get(
                    f"{self.base_url}/models",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                )
                return {"ok": response.status_code < 400, "status_code": response.status_code, "provider": "openai_compatible"}
        except httpx.HTTPError as exc:
            return {"ok": False, "provider": "openai_compatible", "error": type(exc).__name__}
