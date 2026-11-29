from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import AsyncIterator, Sequence
from typing import Any

from aco.models import LLMMessage, LLMResponse, ToolCall
from aco.providers.base import ModelProvider

_TOOL_DIRECTIVE_RE = re.compile(r"\[tool_call:([a-zA-Z0-9_\-]+):(\{.*?\})\]")


class MockProvider(ModelProvider):
    """Deterministic provider for tests, demos, and local development without credentials."""

    async def generate(
        self,
        *,
        model: str,
        messages: Sequence[LLMMessage],
        temperature: float = 0.2,
        tools: list[dict[str, Any]] | None = None,
        response_schema: dict[str, Any] | None = None,
    ) -> LLMResponse:
        del temperature
        user_message = next((m.content for m in reversed(messages) if m.role == "user"), "") or ""
        last_role = messages[-1].role if messages else "user"

        if last_role == "user" and tools:
            match = _TOOL_DIRECTIVE_RE.search(user_message)
            if match:
                tool_name, raw_args = match.group(1), match.group(2)
                try:
                    parsed_args = json.loads(raw_args)
                except json.JSONDecodeError:
                    parsed_args = {}
                return LLMResponse(
                    content="",
                    tool_calls=[ToolCall(name=tool_name, arguments=parsed_args)],
                    input_tokens=max(1, len(user_message) // 4),
                    output_tokens=16,
                    estimated_cost_usd=0.0,
                    model=model,
                )

        if last_role == "tool":
            tool_payload = messages[-1].content or ""
            content = f"[mock:{model}] Tool observation processed: {tool_payload[:800]}"
        elif response_schema:
            props = response_schema.get("properties", {})
            sample: dict[str, Any] = {}
            for key, spec in props.items():
                t = spec.get("type", "string")
                if t == "integer":
                    sample[key] = 1
                elif t == "number":
                    sample[key] = 1.0
                elif t == "boolean":
                    sample[key] = True
                elif t == "array":
                    sample[key] = [user_message[:80]]
                else:
                    sample[key] = f"mock:{key}:{user_message[:120]}"
            content = json.dumps(sample)
        else:
            content = f"[mock:{model}] Completed task: {user_message[:1200]}"

        in_tokens = max(1, sum(len(m.content or "") for m in messages) // 4)
        out_tokens = max(1, len(content) // 4)
        return LLMResponse(
            content=content,
            input_tokens=in_tokens,
            output_tokens=out_tokens,
            estimated_cost_usd=0.0,
            model=model,
        )

    async def stream(
        self,
        *,
        model: str,
        messages: Sequence[LLMMessage],
        temperature: float = 0.2,
        tools: list[dict[str, Any]] | None = None,
    ) -> AsyncIterator[str]:
        response = await self.generate(model=model, messages=messages, temperature=temperature, tools=tools)
        words = response.content.split(" ")
        for idx, word in enumerate(words):
            yield word + (" " if idx < len(words) - 1 else "")

    async def embed(self, texts: list[str], *, model: str | None = None) -> list[list[float]]:
        del model
        vectors: list[list[float]] = []
        dims = 64
        for text in texts:
            vec = [0.0] * dims
            tokens = re.findall(r"[a-z0-9]+", text.lower())
            if not tokens:
                vectors.append(vec)
                continue
            for token in tokens:
                digest = hashlib.sha256(token.encode("utf-8")).digest()
                bucket = int.from_bytes(digest[:2], "big") % dims
                sign = 1.0 if digest[2] % 2 == 0 else -1.0
                vec[bucket] += sign
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            vectors.append([round(v / norm, 6) for v in vec])
        return vectors

    async def health_check(self) -> dict[str, Any]:
        return {"ok": True, "provider": "mock", "mode": "deterministic"}
