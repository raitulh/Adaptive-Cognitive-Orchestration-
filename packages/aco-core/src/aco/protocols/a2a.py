from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any
from uuid import uuid4

import httpx
from pydantic import BaseModel, Field

from aco.errors import ProtocolError
from aco.security.ssrf import validate_outbound_url


class AgentCard(BaseModel):
    name: str
    description: str = ""
    url: str
    version: str = "1.0"
    skills: list[str] = Field(default_factory=list)
    capabilities: dict[str, Any] = Field(default_factory=dict)


class A2ATaskRequest(BaseModel):
    task_id: str = Field(default_factory=lambda: str(uuid4()))
    input: str
    context: dict[str, Any] = Field(default_factory=dict)


class A2ATaskResponse(BaseModel):
    task_id: str
    status: str
    output: str = ""
    artifacts: list[dict[str, Any]] = Field(default_factory=list)


A2ATransport = Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]


class A2AAdapter:
    """A2A-compatible adapter for communicating with external agent endpoints."""

    def __init__(
        self,
        *,
        base_url: str,
        auth_token: str | None = None,
        allow_private: bool = False,
        transport: A2ATransport | None = None,
        timeout: float = 30.0,
    ) -> None:
        if transport is None:
            validate_outbound_url(base_url, allow_private=allow_private)
        self.base_url = base_url.rstrip("/")
        self.auth_token = auth_token
        self.transport = transport
        self.timeout = timeout

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.auth_token:
            headers["Authorization"] = f"Bearer {self.auth_token}"
        return headers

    async def fetch_agent_card(self) -> AgentCard:
        url = f"{self.base_url}/.well-known/agent.json"
        if self.transport is not None:
            data = await self.transport(url, {})
        else:
            try:
                async with httpx.AsyncClient(timeout=self.timeout) as client:
                    response = await client.get(url, headers=self._headers())
                    response.raise_for_status()
                    data = response.json()
            except httpx.HTTPError as exc:
                raise ProtocolError(f"Failed to fetch A2A agent card: {exc}") from exc
        return AgentCard.model_validate(data)

    async def send_task(self, request: A2ATaskRequest) -> A2ATaskResponse:
        rpc_payload = {
            "jsonrpc": "2.0",
            "id": request.task_id,
            "method": "tasks/send",
            "params": {
                "id": request.task_id,
                "message": {"role": "user", "parts": [{"type": "text", "text": request.input}]},
                "metadata": request.context,
            },
        }
        if self.transport is not None:
            data = await self.transport(self.base_url, rpc_payload)
        else:
            try:
                async with httpx.AsyncClient(timeout=self.timeout) as client:
                    response = await client.post(self.base_url, json=rpc_payload, headers=self._headers())
                    response.raise_for_status()
                    data = response.json()
            except httpx.HTTPError as exc:
                raise ProtocolError(f"Failed to send A2A task: {exc}") from exc

        if "error" in data and data["error"] is not None:
            raise ProtocolError(f"A2A remote error: {data['error']}")

        result = data.get("result") or {}
        status = str(result.get("status", {}).get("state", result.get("status", "completed")))
        output_parts = result.get("artifacts", [])
        text = str(result.get("output", ""))
        if not text and output_parts:
            first_parts = output_parts[0].get("parts", [])
            if first_parts:
                text = str(first_parts[0].get("text", ""))
        return A2ATaskResponse(
            task_id=str(result.get("id", request.task_id)),
            status=status,
            output=text,
            artifacts=output_parts,
        )
