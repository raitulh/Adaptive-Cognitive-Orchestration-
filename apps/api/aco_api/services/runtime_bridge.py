from __future__ import annotations

from aco import (
    Agent,
    AnthropicProvider,
    GeminiProvider,
    OllamaProvider,
    OpenAICompatibleProvider,
    ProviderRegistry,
    ToolRegistry,
    create_builtin_tools,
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
            registry.register(
                provider_name,
                OpenAICompatibleProvider(
                    api_key=api_key,
                    base_url=conn.base_url or settings.openai_base_url,
                ),
            )
            registry.register(
                f"conn:{conn.id}",
                OpenAICompatibleProvider(
                    api_key=api_key,
                    base_url=conn.base_url or settings.openai_base_url,
                ),
            )
        elif provider_name == "anthropic" and api_key:
            registry.register("anthropic", AnthropicProvider(api_key=api_key, base_url=conn.base_url or "https://api.anthropic.com/v1"))
        elif provider_name == "gemini" and api_key:
            registry.register("gemini", GeminiProvider(api_key=api_key, base_url=conn.base_url or "https://generativelanguage.googleapis.com/v1beta"))
        elif provider_name == "ollama":
            registry.register("ollama", OllamaProvider(base_url=conn.base_url or settings.ollama_base_url))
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
        else:
            # Safe declarative echo/stub handler for custom registered tools unless HTTP configured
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
