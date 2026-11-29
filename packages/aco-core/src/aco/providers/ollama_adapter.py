from __future__ import annotations

import json
from collections.abc import AsyncIterator, Sequence
from typing import Any
from uuid import uuid4

import httpx

from aco.errors import PermanentProviderError, TransientProviderError
from aco.models import LLMMessage, LLMResponse, ToolCall
from aco.providers.base import ModelProvider


class OllamaProvider(ModelProvider):
    """Local model adapter via Ollama's HTTP REST API."""

    def __init__(
        self,
        *,
        base_url: str = "http://localhost:11434",
        timeout: float = 120.0,
        max_retries: int = 1,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_retries = max_retries

    @staticmethod
    def _serialize_messages(messages: Sequence[LLMMessage]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for msg in messages:
            item: dict[str, Any] = {"role": msg.role, "content": msg.content or ""}
            if msg.tool_calls:
                item["tool_calls"] = [
                    {"function": {"name": tc.name, "arguments": tc.arguments}} for tc in msg.tool_calls
                ]
            out.append(item)
        return out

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
            "messages": self._serialize_messages(messages),
            "stream": False,
            "options": {"temperature": temperature},
        }
        if tools:
            payload["tools"] = tools
        if response_schema:
            payload["format"] = response_schema

        async def _call() -> LLMResponse:
            try:
                async with httpx.AsyncClient(timeout=self.timeout) as client:
                    response = await client.post(f"{self.base_url}/api/chat", json=payload)
                    if response.status_code >= 400:
                        raise self.classify_http_error(response.status_code, response.text[:300])
                    data = response.json()
                message = data.get("message") or {}
                calls: list[ToolCall] = []
                for tc in message.get("tool_calls") or []:
                    fn = tc.get("function") or {}
                    args = fn.get("arguments") or {}
                    if isinstance(args, str):
                        args = json.loads(args)
                    calls.append(ToolCall(id=f"ollama_{uuid4().hex[:10]}", name=fn.get("name", ""), arguments=args))
                return LLMResponse(
                    content=message.get("content") or "",
                    tool_calls=calls,
                    input_tokens=data.get("prompt_eval_count"),
                    output_tokens=data.get("eval_count"),
                    estimated_cost_usd=0.0,
                    model=model,
                )
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                raise TransientProviderError(f"Ollama transport error: {type(exc).__name__}") from exc
            except (KeyError, ValueError, TypeError) as exc:
                raise PermanentProviderError(f"Malformed Ollama response: {exc}") from exc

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
            "messages": self._serialize_messages(messages),
            "stream": True,
            "options": {"temperature": temperature},
        }
        if tools:
            payload["tools"] = tools
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                async with client.stream("POST", f"{self.base_url}/api/chat", json=payload) as response:
                    if response.status_code >= 400:
                        body = await response.aread()
                        raise self.classify_http_error(response.status_code, body.decode("utf-8", "ignore")[:300])
                    async for line in response.aiter_lines():
                        if not line:
                            continue
                        data = json.loads(line)
                        chunk = data.get("message", {}).get("content")
                        if chunk:
                            yield chunk
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise TransientProviderError(f"Ollama stream error: {type(exc).__name__}") from exc

    async def embed(self, texts: list[str], *, model: str | None = None) -> list[list[float]]:
        embed_model = model or "nomic-embed-text"
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(
                    f"{self.base_url}/api/embed",
                    json={"model": embed_model, "input": texts},
                )
                if response.status_code >= 400:
                    raise self.classify_http_error(response.status_code, response.text[:300])
                data = response.json()
                return data["embeddings"]
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise TransientProviderError(f"Ollama embed error: {type(exc).__name__}") from exc

    async def health_check(self) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(f"{self.base_url}/api/tags")
                models = [m.get("name") for m in response.json().get("models", [])] if response.status_code < 400 else []
                return {"ok": response.status_code < 400, "status_code": response.status_code, "provider": "ollama", "models": models}
        except httpx.HTTPError as exc:
            return {"ok": False, "provider": "ollama", "error": type(exc).__name__}
