from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any
from uuid import uuid4

import httpx

from aco.errors import ProtocolError
from aco.security.ssrf import build_ssrf_safe_async_client, validate_outbound_url
from aco.tools.base import Tool

MCPTransport = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


class MCPClient:
    """JSON-RPC 2.0 client adapter for external MCP-compatible tool/resource servers.

    Note: Implements the core JSON-RPC 2.0 initialize, tools/list, tools/call,
    resources/list, and resources/read methods. Full protocol conformance requires
    running the external MCP conformance suite against a target server.
    """

    def __init__(
        self,
        *,
        endpoint: str | None = None,
        transport: MCPTransport | None = None,
        headers: dict[str, str] | None = None,
        allow_private: bool = False,
        timeout: float = 20.0,
    ) -> None:
        if not endpoint and transport is None:
            raise ValueError("Either endpoint or custom transport callable is required")
        if endpoint and transport is None:
            validate_outbound_url(endpoint, allow_private=allow_private)
        self.endpoint = endpoint
        self._transport = transport
        self.headers = headers or {}
        self.allow_private = allow_private
        self.timeout = timeout
        self.server_capabilities: dict[str, Any] = {}

    async def _rpc(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = {
            "jsonrpc": "2.0",
            "id": str(uuid4()),
            "method": method,
            "params": params or {},
        }
        if self._transport is not None:
            data = await self._transport(payload)
        else:
            assert self.endpoint is not None
            try:
                async with build_ssrf_safe_async_client(allow_private=self.allow_private, timeout=self.timeout) as client:
                    response = await client.post(self.endpoint, json=payload, headers=self.headers)
                    response.raise_for_status()
                    data = response.json()
            except httpx.HTTPError as exc:
                raise ProtocolError(f"MCP transport failure for '{method}': {exc}") from exc

        if "error" in data and data["error"] is not None:
            err = data["error"]
            raise ProtocolError(f"MCP error ({err.get('code')}): {err.get('message')}")
        return data.get("result") or {}

    async def initialize(self, *, client_name: str = "aco-runtime", client_version: str = "0.2.0") -> dict[str, Any]:
        result = await self._rpc("initialize", {
            "protocolVersion": "2024-11-05",
            "clientInfo": {"name": client_name, "version": client_version},
            "capabilities": {},
        })
        self.server_capabilities = result.get("capabilities") or {}
        return result

    async def list_tools(self) -> list[dict[str, Any]]:
        result = await self._rpc("tools/list")
        return list(result.get("tools") or [])

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return await self._rpc("tools/call", {"name": name, "arguments": arguments})

    async def list_resources(self) -> list[dict[str, Any]]:
        result = await self._rpc("resources/list")
        return list(result.get("resources") or [])

    async def read_resource(self, uri: str) -> dict[str, Any]:
        return await self._rpc("resources/read", {"uri": uri})

    async def as_aco_tools(self, *, permission: str = "mcp:execute", requires_approval: bool = False) -> list[Tool]:
        descriptors = await self.list_tools()
        tools: list[Tool] = []
        for desc in descriptors:
            tool_name = str(desc["name"])

            async def _handler(args: dict[str, Any], _name: str = tool_name) -> Any:
                return await self.call_tool(_name, args)

            tools.append(Tool(
                name=tool_name,
                description=str(desc.get("description") or f"MCP tool {tool_name}"),
                handler=_handler,
                parameters=desc.get("inputSchema") or {"type": "object", "properties": {}},
                required_permission=permission,
                requires_approval=requires_approval,
                idempotent=False,
                tags=["mcp"],
            ))
        return tools
