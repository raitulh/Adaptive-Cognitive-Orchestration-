from __future__ import annotations

import asyncio
import inspect
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable

from aco.errors import ApprovalRequiredError, ToolPermissionError, ToolValidationError
from aco.security.redaction import redact_secrets

ToolHandler = Callable[[dict[str, Any]], Any | Awaitable[Any]]


def validate_json_schema(schema: dict[str, Any], value: Any, *, label: str = "arguments") -> None:
    expected_root = schema.get("type")
    if expected_root == "object" and not isinstance(value, dict):
        raise ToolValidationError(f"Tool {label} must be an object")
    if expected_root == "array" and not isinstance(value, list):
        raise ToolValidationError(f"Tool {label} must be an array")
    if expected_root == "string" and not isinstance(value, str):
        raise ToolValidationError(f"Tool {label} must be a string")
    if not isinstance(value, dict):
        return
    props = schema.get("properties", {})
    required = schema.get("required", [])
    missing = [key for key in required if key not in value]
    if missing:
        raise ToolValidationError(f"Missing required tool {label}: {', '.join(missing)}")
    if schema.get("additionalProperties") is False:
        extras = set(value) - set(props)
        if extras:
            raise ToolValidationError(f"Unexpected tool {label}: {', '.join(sorted(extras))}")
    for key, item in value.items():
        prop_schema = props.get(key, {})
        expected = prop_schema.get("type")
        if expected == "string" and not isinstance(item, str):
            raise ToolValidationError(f"Argument '{key}' must be a string")
        if expected == "number" and (isinstance(item, bool) or not isinstance(item, (int, float))):
            raise ToolValidationError(f"Argument '{key}' must be a number")
        if expected == "integer" and (isinstance(item, bool) or not isinstance(item, int)):
            raise ToolValidationError(f"Argument '{key}' must be an integer")
        if expected == "boolean" and not isinstance(item, bool):
            raise ToolValidationError(f"Argument '{key}' must be a boolean")
        if expected == "array" and not isinstance(item, list):
            raise ToolValidationError(f"Argument '{key}' must be an array")
        if expected == "object" and not isinstance(item, dict):
            raise ToolValidationError(f"Argument '{key}' must be an object")
        enum_vals = prop_schema.get("enum")
        if enum_vals is not None and item not in enum_vals:
            raise ToolValidationError(f"Argument '{key}' must be one of {enum_vals}")


@dataclass(slots=True)
class ToolExecutionRecord:
    tool_name: str
    version: str
    arguments: dict[str, Any]
    status: str
    duration_ms: float
    error: str | None = None
    executed_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass(slots=True)
class Tool:
    name: str
    description: str
    handler: ToolHandler
    parameters: dict[str, Any]
    required_permission: str = "tool:execute"
    version: str = "1.0.0"
    timeout_seconds: float = 30.0
    requires_approval: bool = False
    idempotent: bool = True
    output_schema: dict[str, Any] | None = None
    tags: list[str] = field(default_factory=list)

    def provider_schema(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }

    async def execute(
        self,
        arguments: dict[str, Any],
        permissions: set[str],
        *,
        approved: bool = False,
        timeout_override: float | None = None,
    ) -> Any:
        if self.required_permission not in permissions and "*" not in permissions:
            raise ToolPermissionError(
                f"Missing permission '{self.required_permission}' for tool '{self.name}'"
            )
        if self.requires_approval and not approved:
            raise ApprovalRequiredError(
                f"Tool '{self.name}' requires explicit approval before execution"
            )
        validate_json_schema(self.parameters, arguments, label="arguments")
        effective_timeout = timeout_override or self.timeout_seconds

        async def _invoke() -> Any:
            result = self.handler(arguments)
            if inspect.isawaitable(result):
                return await result
            return result

        output = await asyncio.wait_for(_invoke(), timeout=effective_timeout)
        if self.output_schema is not None:
            validate_json_schema(self.output_schema, output, label="output")
        return output


class ToolRegistry:
    """Versioned, permission-checked tool registry with execution logging."""

    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}
        self._versions: dict[tuple[str, str], Tool] = {}
        self.logs: list[ToolExecutionRecord] = []

    def register(self, tool: Tool, *, replace: bool = False) -> None:
        if tool.name in self._tools and not replace:
            raise ValueError(f"Tool '{tool.name}' is already registered")
        self._tools[tool.name] = tool
        self._versions[(tool.name, tool.version)] = tool

    def get(self, name: str, *, version: str | None = None) -> Tool:
        if version is not None:
            try:
                return self._versions[(name, version)]
            except KeyError as exc:
                raise ToolValidationError(f"Unknown tool '{name}' version '{version}'") from exc
        try:
            return self._tools[name]
        except KeyError as exc:
            raise ToolValidationError(f"Unknown tool '{name}'") from exc

    def list_tools(self) -> list[Tool]:
        return list(self._tools.values())

    def discover(self, query: str = "", *, tag: str | None = None) -> list[Tool]:
        q = query.strip().lower()
        results: list[Tool] = []
        for tool in self._tools.values():
            if tag and tag not in tool.tags:
                continue
            if not q or q in tool.name.lower() or q in tool.description.lower():
                results.append(tool)
        return results

    def schemas(self, allowed: list[str]) -> list[dict[str, Any]]:
        return [self._tools[name].provider_schema() for name in allowed if name in self._tools]

    async def invoke(
        self,
        name: str,
        arguments: dict[str, Any],
        permissions: set[str],
        *,
        approved: bool = False,
    ) -> Any:
        tool = self.get(name)
        t0 = time.perf_counter()
        safe_args = redact_secrets(arguments)
        try:
            result = await tool.execute(arguments, permissions, approved=approved)
            self._append_log(ToolExecutionRecord(
                tool_name=tool.name,
                version=tool.version,
                arguments=safe_args if isinstance(safe_args, dict) else {},
                status="completed",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 3),
            ))
            return result
        except Exception as exc:
            self._append_log(ToolExecutionRecord(
                tool_name=tool.name,
                version=tool.version,
                arguments=safe_args if isinstance(safe_args, dict) else {},
                status="failed",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                error=redact_secrets(f"{type(exc).__name__}: {exc}"),
            ))
            raise

    def _append_log(self, entry: ToolExecutionRecord) -> None:
        self.logs.append(entry)
        if len(self.logs) > 1000:
            self.logs = self.logs[-500:]
