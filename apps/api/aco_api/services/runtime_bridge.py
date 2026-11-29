from __future__ import annotations

from aco import (
    Agent,
    AnthropicProvider,
    GeminiProvider,
    MCPClient,
    OllamaProvider,
    OpenAICompatibleProvider,
    ProviderRegistry,
    ToolRegistry,
    build_ssrf_safe_async_client,
    create_builtin_tools,
    validate_outbound_url_async,
)
from aco.tools.base import Tool
from aco.tools.builtin import _process_json
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aco_api.config import get_settings
from aco_api.models import AgentRecord, EncryptedSecret, ModelConnection, ToolRecord
from aco_api.security import decrypt_secret


async def build_provider_registry(
    db: AsyncSession,
    *,
    organization_id: str,
    project_id: str | None = None,
) -> ProviderRegistry:
    settings = get_settings()
    registry = ProviderRegistry()
    if settings.openai_api_key:
        registry.register("openai", OpenAICompatibleProvider(
            api_key=settings.openai_api_key,
            base_url=settings.openai_base_url,
        ))
    if settings.anthropic_api_key:
        registry.register("anthropic", AnthropicProvider(api_key=settings.anthropic_api_key))
    if settings.gemini_api_key:
        registry.register("gemini", GeminiProvider(api_key=settings.gemini_api_key))
    if settings.ollama_base_url:
        registry.register("ollama", OllamaProvider(base_url=settings.ollama_base_url))

    connections = (await db.scalars(
        select(ModelConnection).where(ModelConnection.organization_id == organization_id)
    )).all()
    for conn in connections:
        if conn.project_id and project_id and conn.project_id != project_id:
            continue
        api_key: str | None = None
        if conn.secret_id:
            secret_row = await db.get(EncryptedSecret, conn.secret_id)
            if secret_row and secret_row.organization_id == organization_id:
                api_key = decrypt_secret(secret_row.envelope_ciphertext)
        provider_name = conn.provider
        if provider_name in {"openai", "openai_compatible"} and api_key:
            adapter = OpenAICompatibleProvider(
                api_key=api_key,
                base_url=conn.base_url or settings.openai_base_url,
            )
            registry.register(provider_name, adapter)
            registry.register(f"conn:{conn.id}", adapter)
        elif provider_name == "anthropic" and api_key:
            adapter = AnthropicProvider(api_key=api_key, base_url=conn.base_url or "https://api.anthropic.com/v1")
            registry.register("anthropic", adapter)
            registry.register(f"conn:{conn.id}", adapter)
        elif provider_name == "gemini" and api_key:
            adapter = GeminiProvider(api_key=api_key, base_url=conn.base_url or "https://generativelanguage.googleapis.com/v1beta")
            registry.register("gemini", adapter)
            registry.register(f"conn:{conn.id}", adapter)
        elif provider_name == "ollama":
            adapter = OllamaProvider(base_url=conn.base_url or settings.ollama_base_url)
            registry.register("ollama", adapter)
            registry.register(f"conn:{conn.id}", adapter)
    return registry


async def build_tool_registry(
    db: AsyncSession,
    *,
    organization_id: str,
    project_id: str | None = None,
) -> ToolRegistry:
    registry = create_builtin_tools(enable_http=True)
    custom_tools = (await db.scalars(
        select(ToolRecord).where(ToolRecord.organization_id == organization_id)
    )).all()
    for row in custom_tools:
        if row.project_id and project_id and row.project_id != project_id:
            continue
        if row.name in {t.name for t in registry.list_tools()}:
            continue
        cfg = dict(row.config or {})
        if row.kind == "json_transform":
            registry.register(Tool(
                name=row.name,
                description=row.description,
                handler=_process_json,
                parameters=row.input_schema or {"type": "object", "properties": {}},
                output_schema=row.output_schema,
                required_permission=row.permission_scope,
                version=row.version,
                requires_approval=row.requires_approval,
            ))
        elif row.kind in {"http", "webhook", "api"} and cfg.get("url"):
            endpoint_url = str(cfg["url"])
            default_method = str(cfg.get("method", "POST")).upper()
            default_headers = {str(k): str(v) for k, v in (cfg.get("headers") or {}).items()}
            allow_private = bool(cfg.get("allow_private", False))

            async def _http_tool_handler(
                args: dict,
                _url: str = endpoint_url,
                _method: str = default_method,
                _headers: dict[str, str] = default_headers,
                _allow_priv: bool = allow_private,
            ) -> dict:
                target_url = await validate_outbound_url_async(
                    str(args.get("url") or _url), allow_private=_allow_priv
                )
                method = str(args.get("method") or _method).upper()
                async with build_ssrf_safe_async_client(allow_private=_allow_priv, timeout=15.0) as client:
                    resp = await client.request(
                        method,
                        target_url,
                        headers=_headers,
                        json=args if method in {"POST", "PUT", "PATCH"} else None,
                    )
                    return {
                        "status_code": resp.status_code,
                        "body": resp.text[:16384],
                        "truncated": len(resp.text) > 16384,
                    }

            registry.register(Tool(
                name=row.name,
                description=row.description,
                handler=_http_tool_handler,
                parameters=row.input_schema or {"type": "object", "properties": {}},
                output_schema=row.output_schema,
                required_permission=row.permission_scope,
                version=row.version,
                requires_approval=row.requires_approval,
            ))
        elif row.kind == "mcp" and cfg.get("endpoint"):
            mcp_endpoint = str(cfg["endpoint"])
            mcp_tool_name = str(cfg.get("tool_name") or row.name)
            mcp_headers = {str(k): str(v) for k, v in (cfg.get("headers") or {}).items()}
            allow_private = bool(cfg.get("allow_private", False))

            async def _mcp_tool_handler(
                args: dict,
                _ep: str = mcp_endpoint,
                _tname: str = mcp_tool_name,
                _hdrs: dict[str, str] = mcp_headers,
                _priv: bool = allow_private,
            ) -> dict:
                client = MCPClient(endpoint=_ep, headers=_hdrs, allow_private=_priv)
                return await client.call_tool(_tname, args)

            registry.register(Tool(
                name=row.name,
                description=row.description,
                handler=_mcp_tool_handler,
                parameters=row.input_schema or {"type": "object", "properties": {}},
                output_schema=row.output_schema,
                required_permission=row.permission_scope,
                version=row.version,
                requires_approval=row.requires_approval,
            ))
        else:
            # Purely declarative tool without remote endpoint
            async def _custom_handler(args: dict, _name: str = row.name) -> dict:
                return {"tool": _name, "status": "ok", "received": args}

            registry.register(Tool(
                name=row.name,
                description=row.description,
                handler=_custom_handler,
                parameters=row.input_schema or {"type": "object", "properties": {}},
                output_schema=row.output_schema,
                required_permission=row.permission_scope,
                version=row.version,
                requires_approval=row.requires_approval,
            ))
    return registry


def agent_from_record(record: AgentRecord) -> Agent:
    cfg = dict(record.config or {})
    return Agent(
        name=record.name,
        role=record.role,
        instructions=cfg.get("instructions", "Complete the assigned task accurately and concisely."),
        provider=cfg.get("provider", "mock"),
        model=cfg.get("model", "mock-model"),
        temperature=float(cfg.get("temperature", 0.2)),
        tools=list(cfg.get("allowed_tools", [])),
        permissions=list(cfg.get("permissions", ["tool:execute"])),
        max_tool_calls=int(cfg.get("max_tool_calls", 5)),
        timeout_seconds=float(cfg.get("timeout_seconds", 60.0)),
        max_retries=int(cfg.get("max_retries", 1)),
        memory_enabled=bool(cfg.get("memory_enabled", True)),
        output_schema=cfg.get("output_schema"),
        agent_id=record.id,
    )
