from __future__ import annotations

import json
from collections.abc import AsyncIterator, Sequence
from typing import Any
from uuid import uuid4

import httpx

from aco.errors import PermanentProviderError, TransientProviderError
from aco.models import LLMMessage, LLMResponse, ProviderPricing, ToolCall
from aco.providers.base import ModelProvider
from aco.security.redaction import redact_string


class GeminiProvider(ModelProvider):
    """Google Gemini API adapter over httpx with function calling and usage accounting."""

    pricing_table = {
        "gemini-2.5-flash": ProviderPricing(input_per_1m_usd=0.15, output_per_1m_usd=0.60),
        "gemini-2.5-pro": ProviderPricing(input_per_1m_usd=1.25, output_per_1m_usd=10.0),
        "gemini-2.0-flash": ProviderPricing(input_per_1m_usd=0.10, output_per_1m_usd=0.40),
    }

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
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
    def _build_payload(
        messages: Sequence[LLMMessage],
        temperature: float,
        tools: list[dict[str, Any]] | None,
        response_schema: dict[str, Any] | None,
    ) -> dict[str, Any]:
        system_parts: list[str] = []
        contents: list[dict[str, Any]] = []
        for msg in messages:
            if msg.role == "system":
                if msg.content:
                    system_parts.append(msg.content)
            elif msg.role == "tool":
                contents.append({
                    "role": "user",
                    "parts": [{"functionResponse": {"name": msg.tool_call_id or "tool", "response": {"result": msg.content or ""}}}],
                })
            elif msg.role == "assistant":
                parts: list[dict[str, Any]] = []
                if msg.content:
                    parts.append({"text": msg.content})
                if msg.tool_calls:
                    for tc in msg.tool_calls:
                        parts.append({"functionCall": {"name": tc.name, "args": tc.arguments}})
                contents.append({"role": "model", "parts": parts or [{"text": ""}]})
            else:
                contents.append({"role": "user", "parts": [{"text": msg.content or ""}]})

        gen_config: dict[str, Any] = {"temperature": temperature}
        if response_schema:
            gen_config["responseMimeType"] = "application/json"
            gen_config["responseSchema"] = response_schema

        payload: dict[str, Any] = {"contents": contents, "generationConfig": gen_config}
        if system_parts:
            payload["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}
        if tools:
            declarations = []
            for t in tools:
                fn = t.get("function", {})
                declarations.append({
                    "name": fn.get("name"),
                    "description": fn.get("description", ""),
                    "parameters": fn.get("parameters", {"type": "object", "properties": {}}),
                })
            payload["tools"] = [{"functionDeclarations": declarations}]
        return payload

    async def generate(
        self,
        *,
        model: str,
        messages: Sequence[LLMMessage],
        temperature: float = 0.2,
        tools: list[dict[str, Any]] | None = None,
        response_schema: dict[str, Any] | None = None,
    ) -> LLMResponse:
        payload = self._build_payload(messages, temperature, tools, response_schema)

        async def _call() -> LLMResponse:
            try:
                async with httpx.AsyncClient(timeout=self.timeout) as client:
                    response = await client.post(
                        f"{self.base_url}/models/{model}:generateContent",
                        headers={"x-goog-api-key": self.api_key},
                        json=payload,
                    )
                    if response.status_code >= 400:
                        raise self.classify_http_error(response.status_code, redact_string(response.text[:300]))
                    data = response.json()
                candidates = data.get("candidates") or []
                parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
                text_parts: list[str] = []
                calls: list[ToolCall] = []
                for part in parts:
                    if "text" in part:
                        text_parts.append(part["text"])
                    if "functionCall" in part:
                        fc = part["functionCall"]
                        calls.append(ToolCall(
                            id=f"call_{uuid4().hex[:12]}",
                            name=fc.get("name", ""),
                            arguments=fc.get("args") or {},
                        ))
                usage = data.get("usageMetadata") or {}
                in_tok = usage.get("promptTokenCount")
                out_tok = usage.get("candidatesTokenCount")
                return LLMResponse(
                    content="\n".join(text_parts),
                    tool_calls=calls,
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    estimated_cost_usd=self.estimate_cost(model, in_tok, out_tok),
                    model=model,
                )
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                raise TransientProviderError(f"Gemini transport error: {type(exc).__name__}") from exc
            except (KeyError, ValueError, TypeError) as exc:
                raise PermanentProviderError(f"Malformed Gemini response: {exc}") from exc

        return await self.with_retries(_call, max_retries=self.max_retries)

    async def stream(
        self,
        *,
        model: str,
        messages: Sequence[LLMMessage],
        temperature: float = 0.2,
        tools: list[dict[str, Any]] | None = None,
    ) -> AsyncIterator[str]:
        payload = self._build_payload(messages, temperature, tools, None)
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                async with client.stream(
                    "POST",
                    f"{self.base_url}/models/{model}:streamGenerateContent?alt=sse",
                    headers={"x-goog-api-key": self.api_key},
                    json=payload,
                ) as response:
                    if response.status_code >= 400:
                        body = await response.aread()
                        raise self.classify_http_error(response.status_code, redact_string(body.decode("utf-8", "ignore")[:300]))
                    async for line in response.aiter_lines():
                        if not line.startswith("data: "):
                            continue
                        data = json.loads(line[6:])
                        parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
                        for part in parts:
                            if "text" in part and part["text"]:
                                yield part["text"]
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise TransientProviderError(f"Gemini stream error: {type(exc).__name__}") from exc

    async def health_check(self) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=min(10.0, self.timeout)) as client:
                response = await client.get(
                    f"{self.base_url}/models",
                    headers={"x-goog-api-key": self.api_key},
                )
                return {"ok": response.status_code < 400, "status_code": response.status_code, "provider": "gemini"}
        except httpx.HTTPError as exc:
            return {"ok": False, "provider": "gemini", "error": type(exc).__name__}
