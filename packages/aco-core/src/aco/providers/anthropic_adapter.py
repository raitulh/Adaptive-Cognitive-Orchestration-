from __future__ import annotations

import json
from collections.abc import AsyncIterator, Sequence
from typing import Any

import httpx

from aco.errors import PermanentProviderError, TransientProviderError
from aco.models import LLMMessage, LLMResponse, ProviderPricing, ToolCall
from aco.providers.base import ModelProvider
from aco.security.redaction import redact_string


class AnthropicProvider(ModelProvider):
    """Native Anthropic Messages API adapter over httpx without requiring optional SDKs."""

    pricing_table = {
        "claude-3-5-sonnet-latest": ProviderPricing(input_per_1m_usd=3.0, output_per_1m_usd=15.0),
        "claude-3-5-haiku-latest": ProviderPricing(input_per_1m_usd=0.80, output_per_1m_usd=4.0),
        "claude-sonnet-4-0": ProviderPricing(input_per_1m_usd=3.0, output_per_1m_usd=15.0),
    }

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://api.anthropic.com/v1",
        timeout: float = 60.0,
        max_tokens: int = 2048,
        max_retries: int = 2,
    ) -> None:
        if not api_key:
            raise ValueError("api_key is required")
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_tokens = max_tokens
        self.max_retries = max_retries

    @staticmethod
    def _convert_messages(messages: Sequence[LLMMessage]) -> tuple[str, list[dict[str, Any]]]:
        system_parts: list[str] = []
        converted: list[dict[str, Any]] = []
        for msg in messages:
            if msg.role == "system":
                if msg.content:
                    system_parts.append(msg.content)
                continue
            if msg.role == "tool":
                converted.append({
                    "role": "user",
                    "content": [{
                        "type": "tool_result",
                        "tool_use_id": msg.tool_call_id or "tool",
                        "content": msg.content or "",
                    }],
                })
                continue
            if msg.role == "assistant" and msg.tool_calls:
                blocks: list[dict[str, Any]] = []
                if msg.content:
                    blocks.append({"type": "text", "text": msg.content})
                for tc in msg.tool_calls:
                    blocks.append({"type": "tool_use", "id": tc.id, "name": tc.name, "input": tc.arguments})
                converted.append({"role": "assistant", "content": blocks})
                continue
            converted.append({"role": "user" if msg.role == "user" else "assistant", "content": msg.content or ""})
        return "\n\n".join(system_parts), converted

    @staticmethod
    def _convert_tools(tools: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
        if not tools:
            return []
        converted: list[dict[str, Any]] = []
        for tool in tools:
            fn = tool.get("function", {})
            converted.append({
                "name": fn.get("name"),
                "description": fn.get("description", ""),
                "input_schema": fn.get("parameters", {"type": "object", "properties": {}}),
            })
        return converted

    def _headers(self) -> dict[str, str]:
        return {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }

    async def generate(
        self,
        *,
        model: str,
        messages: Sequence[LLMMessage],
        temperature: float = 0.2,
        tools: list[dict[str, Any]] | None = None,
        response_schema: dict[str, Any] | None = None,
    ) -> LLMResponse:
        system_prompt, anthropic_msgs = self._convert_messages(messages)
        if response_schema:
            system_prompt += f"\nRespond with valid JSON matching schema: {json.dumps(response_schema)}"
        payload: dict[str, Any] = {
            "model": model,
            "max_tokens": self.max_tokens,
            "temperature": temperature,
            "messages": anthropic_msgs,
        }
        if system_prompt.strip():
            payload["system"] = system_prompt.strip()
        converted_tools = self._convert_tools(tools)
        if converted_tools:
            payload["tools"] = converted_tools

        async def _call() -> LLMResponse:
            try:
                async with httpx.AsyncClient(timeout=self.timeout) as client:
                    response = await client.post(
                        f"{self.base_url}/messages",
                        headers=self._headers(),
                        json=payload,
                    )
                    if response.status_code >= 400:
                        raise self.classify_http_error(response.status_code, redact_string(response.text[:300]))
                    data = response.json()
                text_parts: list[str] = []
                calls: list[ToolCall] = []
                for block in data.get("content", []):
                    if block.get("type") == "text":
                        text_parts.append(block.get("text", ""))
                    elif block.get("type") == "tool_use":
                        calls.append(ToolCall(
                            id=block.get("id", ""),
                            name=block.get("name", ""),
                            arguments=block.get("input") or {},
                        ))
                usage = data.get("usage") or {}
                in_tok = usage.get("input_tokens")
                out_tok = usage.get("output_tokens")
                return LLMResponse(
                    content="\n".join(text_parts),
                    tool_calls=calls,
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    estimated_cost_usd=self.estimate_cost(model, in_tok, out_tok),
                    provider_request_id=data.get("id"),
                    model=model,
                )
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                raise TransientProviderError(f"Anthropic transport error: {type(exc).__name__}") from exc
            except (KeyError, ValueError, TypeError) as exc:
                raise PermanentProviderError(f"Malformed Anthropic response: {exc}") from exc

        return await self.with_retries(_call, max_retries=self.max_retries)

    async def stream(
        self,
        *,
        model: str,
        messages: Sequence[LLMMessage],
        temperature: float = 0.2,
        tools: list[dict[str, Any]] | None = None,
    ) -> AsyncIterator[str]:
        system_prompt, anthropic_msgs = self._convert_messages(messages)
        payload: dict[str, Any] = {
            "model": model,
            "max_tokens": self.max_tokens,
            "temperature": temperature,
            "messages": anthropic_msgs,
            "stream": True,
        }
        if system_prompt.strip():
            payload["system"] = system_prompt.strip()
        converted_tools = self._convert_tools(tools)
        if converted_tools:
            payload["tools"] = converted_tools
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                async with client.stream(
                    "POST", f"{self.base_url}/messages", headers=self._headers(), json=payload
                ) as response:
                    if response.status_code >= 400:
                        body = await response.aread()
                        raise self.classify_http_error(response.status_code, redact_string(body.decode("utf-8", "ignore")[:300]))
                    async for line in response.aiter_lines():
                        if not line.startswith("data: "):
                            continue
                        data = json.loads(line[6:])
                        if data.get("type") == "content_block_delta":
                            delta = data.get("delta", {})
                            if delta.get("type") == "text_delta" and delta.get("text"):
                                yield delta["text"]
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise TransientProviderError(f"Anthropic stream error: {type(exc).__name__}") from exc

    async def health_check(self) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=min(10.0, self.timeout)) as client:
                response = await client.get(f"{self.base_url}/models", headers=self._headers())
                return {"ok": response.status_code < 400, "status_code": response.status_code, "provider": "anthropic"}
        except httpx.HTTPError as exc:
            return {"ok": False, "provider": "anthropic", "error": type(exc).__name__}
