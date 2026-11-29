from __future__ import annotations

from typing import Any

import httpx


class ControlPlaneClient:
    """Async SDK client for interacting with the ACO Control Plane API."""

    def __init__(self, *, base_url: str, api_key: str, timeout: float = 30.0) -> None:
        if not base_url or not api_key:
            raise ValueError("base_url and api_key are required")
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> "ControlPlaneClient":
        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            timeout=self.timeout,
            headers={"Authorization": f"Bearer {self.api_key}"},
        )
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None

    def _require_client(self) -> httpx.AsyncClient:
        if self._client is None:
            raise RuntimeError("Use ControlPlaneClient as an async context manager")
        return self._client

    async def submit_execution(
        self,
        *,
        orchestrator_id: str | None = None,
        workflow_id: str | None = None,
        input: str,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else None
        payload: dict[str, Any] = {"input": input}
        if orchestrator_id:
            payload["orchestrator_id"] = orchestrator_id
        if workflow_id:
            payload["workflow_id"] = workflow_id
        response = await self._require_client().post("/api/v1/sdk/executions", json=payload, headers=headers)
        response.raise_for_status()
        return response.json()

    async def list_executions(self, *, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
        response = await self._require_client().get("/api/v1/sdk/executions", params={"limit": limit, "offset": offset})
        response.raise_for_status()
        return response.json()

    async def get_execution(self, execution_id: str) -> dict[str, Any]:
        response = await self._require_client().get(f"/api/v1/sdk/executions/{execution_id}")
        response.raise_for_status()
        return response.json()

    async def get_execution_events(self, execution_id: str) -> list[dict[str, Any]]:
        response = await self._require_client().get(f"/api/v1/sdk/executions/{execution_id}/events")
        response.raise_for_status()
        return response.json()

    async def cancel_execution(self, execution_id: str) -> dict[str, Any]:
        response = await self._require_client().post(f"/api/v1/sdk/executions/{execution_id}/cancel")
        response.raise_for_status()
        return response.json()

    async def replay_execution(self, execution_id: str) -> dict[str, Any]:
        response = await self._require_client().post(f"/api/v1/sdk/executions/{execution_id}/replay")
        response.raise_for_status()
        return response.json()

    async def inspect_memory(self, *, query: str = "", limit: int = 20) -> list[dict[str, Any]]:
        response = await self._require_client().get("/api/v1/sdk/memory", params={"q": query, "limit": limit})
        response.raise_for_status()
        return response.json()

    async def list_strategies(self) -> list[dict[str, Any]]:
        response = await self._require_client().get("/api/v1/sdk/strategies")
        response.raise_for_status()
        return response.json()

    async def learning_report(self) -> dict[str, Any]:
        response = await self._require_client().get("/api/v1/sdk/learning/report")
        response.raise_for_status()
        return response.json()
