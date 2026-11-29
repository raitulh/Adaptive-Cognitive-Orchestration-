from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Sequence
from typing import Any

from aco.errors import PermanentProviderError, TransientProviderError
from aco.models import LLMMessage, LLMResponse, ProviderPricing


class ModelProvider(ABC):
    """Abstract model provider interface independent of vendor SDKs."""

    pricing_table: dict[str, ProviderPricing] = {}

    @abstractmethod
    async def generate(
        self,
        *,
        model: str,
        messages: Sequence[LLMMessage],
        temperature: float = 0.2,
        tools: list[dict[str, Any]] | None = None,
        response_schema: dict[str, Any] | None = None,
    ) -> LLMResponse:
        raise NotImplementedError

    async def stream(
        self,
        *,
        model: str,
        messages: Sequence[LLMMessage],
        temperature: float = 0.2,
        tools: list[dict[str, Any]] | None = None,
    ) -> AsyncIterator[str]:
        response = await self.generate(model=model, messages=messages, temperature=temperature, tools=tools)
        if response.content:
            yield response.content

    async def embed(self, texts: list[str], *, model: str | None = None) -> list[list[float]]:
        del model
        raise NotImplementedError(f"{type(self).__name__} does not support embeddings")

    async def health_check(self) -> dict[str, Any]:
        return {"ok": True, "provider": type(self).__name__}

    def estimate_cost(self, model: str, input_tokens: int | None, output_tokens: int | None) -> float | None:
        if input_tokens is None and output_tokens is None:
            return None
        pricing = self.pricing_table.get(model)
        if not pricing:
            return None
        in_cost = ((input_tokens or 0) / 1_000_000.0) * pricing.input_per_1m_usd
        out_cost = ((output_tokens or 0) / 1_000_000.0) * pricing.output_per_1m_usd
        return round(in_cost + out_cost, 8)

    @staticmethod
    def classify_http_error(status_code: int, message: str) -> Exception:
        if status_code in {408, 409, 425, 429, 500, 502, 503, 504}:
            return TransientProviderError(f"HTTP {status_code}: {message}")
        return PermanentProviderError(f"HTTP {status_code}: {message}")

    @staticmethod
    async def with_retries(fn, *, max_retries: int = 2, base_delay: float = 0.4):
        last_exc: Exception | None = None
        for attempt in range(max_retries + 1):
            try:
                return await fn()
            except TransientProviderError as exc:
                last_exc = exc
                if attempt >= max_retries:
                    raise
                await asyncio.sleep(base_delay * (2**attempt))
        assert last_exc is not None
        raise last_exc
