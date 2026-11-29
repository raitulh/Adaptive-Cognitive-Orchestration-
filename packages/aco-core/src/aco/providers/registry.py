from __future__ import annotations

from typing import Any

from aco.errors import ConfigurationError
from aco.providers.base import ModelProvider
from aco.providers.mock import MockProvider


class ProviderRegistry:
    """Registry managing model-independent provider adapters and health checks."""

    def __init__(self, *, default_provider: str = "mock") -> None:
        self._providers: dict[str, ModelProvider] = {"mock": MockProvider()}
        self.default_provider = default_provider

    def register(self, name: str, provider: ModelProvider, *, set_default: bool = False) -> None:
        self._providers[name] = provider
        if set_default:
            self.default_provider = name

    def get(self, name: str | None = None) -> ModelProvider:
        target = name or self.default_provider
        try:
            return self._providers[target]
        except KeyError as exc:
            raise ConfigurationError(f"Provider '{target}' is not registered") from exc

    def list_providers(self) -> list[str]:
        return sorted(self._providers.keys())

    async def health_check_all(self) -> dict[str, dict[str, Any]]:
        results: dict[str, dict[str, Any]] = {}
        for name, provider in self._providers.items():
            results[name] = await provider.health_check()
        return results
