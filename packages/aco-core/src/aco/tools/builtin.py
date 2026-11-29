from __future__ import annotations

import ast
import json
import operator
from abc import ABC, abstractmethod
from collections.abc import Callable
from pathlib import Path
from typing import Any

from aco.errors import ToolValidationError
from aco.security.ssrf import build_ssrf_safe_async_client, validate_outbound_url_async
from aco.tools.base import Tool, ToolRegistry

_BINARY: dict[type[ast.operator], Callable[[Any, Any], Any]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY: dict[type[ast.unaryop], Callable[[Any], Any]] = {ast.UAdd: operator.pos, ast.USub: operator.neg}


def _safe_calculate(source: str) -> int | float:
    if len(source) > 300:
        raise ToolValidationError("Expression is too long")
    try:
        tree = ast.parse(source, mode="eval")
    except SyntaxError as exc:
        raise ToolValidationError("Invalid arithmetic expression") from exc

    def visit(node: ast.AST) -> int | float:
        if isinstance(node, ast.Expression):
            return visit(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
            left, right = visit(node.left), visit(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 8:
                raise ToolValidationError("Exponent magnitude is limited to 8")
            result = _BINARY[type(node.op)](left, right)
            if isinstance(result, (int, float)) and abs(result) > 1e100:
                raise ToolValidationError("Result exceeds safe numeric bounds")
            return result
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
            return _UNARY[type(node.op)](visit(node.operand))
        raise ToolValidationError("Only numeric literals and basic arithmetic are allowed")

    return visit(tree)


def _process_json(arguments: dict[str, Any]) -> Any:
    raw = arguments["data"]
    try:
        parsed = json.loads(raw) if isinstance(raw, str) else raw
    except json.JSONDecodeError as exc:
        raise ToolValidationError(f"Invalid JSON input: {exc}") from exc
    op = arguments.get("operation", "extract")
    path = str(arguments.get("path", "")).strip()

    if op == "keys":
        if isinstance(parsed, dict):
            return sorted(parsed.keys())
        raise ToolValidationError("'keys' operation requires a JSON object")

    if op == "pretty":
        return json.dumps(parsed, indent=2, sort_keys=True)

    if op == "extract":
        if not path:
            return parsed
        current = parsed
        for segment in path.split("."):
            if isinstance(current, dict) and segment in current:
                current = current[segment]
            elif isinstance(current, list) and segment.isdigit():
                idx = int(segment)
                if idx >= len(current):
                    raise ToolValidationError(f"Array index out of range: {idx}")
                current = current[idx]
            else:
                raise ToolValidationError(f"Path segment '{segment}' not found")
        return current

    if op == "count":
        if isinstance(parsed, (list, dict, str)):
            return len(parsed)
        raise ToolValidationError("'count' requires a list, object, or string")

    raise ToolValidationError(f"Unsupported JSON operation: {op}")


def restricted_file_reader(root: str | Path) -> Tool:
    allowed_root = Path(root).expanduser().resolve()

    def read_file(arguments: dict[str, Any]) -> str:
        requested = (allowed_root / arguments["path"]).resolve()
        if requested != allowed_root and allowed_root not in requested.parents:
            raise ToolValidationError("Path is outside the configured read root")
        if not requested.is_file():
            raise ToolValidationError("Requested file does not exist")
        if requested.stat().st_size > 1_000_000:
            raise ToolValidationError("File exceeds the 1 MB read limit")
        return requested.read_text(encoding="utf-8")

    return Tool(
        name="read_text_file",
        description="Read a UTF-8 text file under the configured allowlisted root.",
        handler=read_file,
        parameters={
            "type": "object",
            "properties": {"path": {"type": "string", "description": "Path relative to the configured root"}},
            "required": ["path"],
            "additionalProperties": False,
        },
        required_permission="filesystem:read",
        tags=["filesystem", "builtin"],
    )


def safe_http_client(*, allow_private: bool = False, max_bytes: int = 262_144) -> Tool:
    async def http_request(arguments: dict[str, Any]) -> dict[str, Any]:
        url = await validate_outbound_url_async(arguments["url"], allow_private=allow_private)
        method = str(arguments.get("method", "GET")).upper()
        if method not in {"GET", "POST", "HEAD"}:
            raise ToolValidationError("HTTP method must be GET, POST, or HEAD")
        headers = arguments.get("headers") or {}
        if not isinstance(headers, dict):
            raise ToolValidationError("headers must be an object")
        body = arguments.get("body")
        async with build_ssrf_safe_async_client(allow_private=allow_private, timeout=15.0) as client:
            response = await client.request(
                method,
                url,
                headers={str(k): str(v) for k, v in headers.items()},
                json=body if isinstance(body, (dict, list)) else None,
                content=body if isinstance(body, str) else None,
            )
            content = response.content[:max_bytes]
            return {
                "status_code": response.status_code,
                "headers": dict(list(response.headers.items())[:25]),
                "body": content.decode("utf-8", errors="replace"),
                "truncated": len(response.content) > max_bytes,
            }

    return Tool(
        name="http_client",
        description="Perform an SSRF-validated outbound HTTP GET/POST/HEAD request.",
        handler=http_request,
        parameters={
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "Public HTTP/HTTPS URL"},
                "method": {"type": "string", "enum": ["GET", "POST", "HEAD"]},
                "headers": {"type": "object"},
                "body": {"type": "string"},
            },
            "required": ["url"],
            "additionalProperties": False,
        },
        required_permission="network:http",
        idempotent=False,
        tags=["network", "builtin"],
    )


class SearchBackend(ABC):
    """Pluggable search adapter interface for agent search tools."""

    @abstractmethod
    async def search(self, query: str, *, limit: int = 5) -> list[dict[str, str]]:
        raise NotImplementedError


class InMemorySearchBackend(SearchBackend):
    def __init__(self, documents: list[dict[str, str]] | None = None) -> None:
        self.documents = documents or []

    async def search(self, query: str, *, limit: int = 5) -> list[dict[str, str]]:
        terms = {t for t in query.lower().split() if t}
        scored: list[tuple[int, dict[str, str]]] = []
        for doc in self.documents:
            hay = f"{doc.get('title', '')} {doc.get('snippet', '')}".lower()
            score = sum(1 for term in terms if term in hay)
            if score > 0:
                scored.append((score, doc))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [item[1] for item in scored[:limit]]


def search_tool(backend: SearchBackend) -> Tool:
    async def run_search(arguments: dict[str, Any]) -> list[dict[str, str]]:
        limit = int(arguments.get("limit", 5))
        return await backend.search(arguments["query"], limit=max(1, min(limit, 20)))

    return Tool(
        name="search",
        description="Query the configured search adapter backend.",
        handler=run_search,
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "limit": {"type": "integer"},
            },
            "required": ["query"],
            "additionalProperties": False,
        },
        required_permission="tool:execute",
        tags=["search", "builtin"],
    )


def create_builtin_tools(
    *,
    file_root: str | Path | None = None,
    enable_http: bool = True,
    search_backend: SearchBackend | None = None,
) -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(Tool(
        name="calculator",
        description="Evaluate a basic arithmetic expression without executing Python code.",
        handler=lambda arguments: _safe_calculate(arguments["expression"]),
        parameters={
            "type": "object",
            "properties": {"expression": {"type": "string", "description": "Arithmetic expression"}},
            "required": ["expression"],
            "additionalProperties": False,
        },
        tags=["math", "builtin"],
    ))
    registry.register(Tool(
        name="json_processor",
        description="Safely parse, extract paths from, count, or format JSON payloads.",
        handler=_process_json,
        parameters={
            "type": "object",
            "properties": {
                "data": {"type": "string", "description": "JSON string to process"},
                "operation": {"type": "string", "enum": ["extract", "keys", "pretty", "count"]},
                "path": {"type": "string", "description": "Dot-separated path for extract"},
            },
            "required": ["data"],
            "additionalProperties": False,
        },
        tags=["json", "builtin"],
    ))
    if file_root is not None:
        registry.register(restricted_file_reader(file_root))
    if enable_http:
        registry.register(safe_http_client())
    if search_backend is not None:
        registry.register(search_tool(search_backend))
    return registry
