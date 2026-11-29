from __future__ import annotations

from datetime import datetime, timezone

from aco import AnthropicProvider, GeminiProvider, MockProvider, OllamaProvider, OpenAICompatibleProvider
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aco_api.db import get_db
from aco_api.dependencies import get_project_in_org, require_org_context
from aco_api.models import EncryptedSecret, ModelConnection, Organization, OrganizationMember, User
from aco_api.schemas import ModelConnectionCreate, ProviderTestIn
from aco_api.security import decrypt_secret, encrypt_secret
from aco_api.services.audit import record_audit_log

router = APIRouter(prefix="/api/v1", tags=["models"])

SUPPORTED_PROVIDERS = [
    {"id": "mock", "name": "Mock Provider", "requires_key": False, "supports_local": True, "default_model": "mock-model"},
    {"id": "openai", "name": "OpenAI", "requires_key": True, "supports_local": False, "default_model": "gpt-4o-mini"},
    {"id": "anthropic", "name": "Anthropic", "requires_key": True, "supports_local": False, "default_model": "claude-3-5-sonnet-latest"},
    {"id": "gemini", "name": "Google Gemini", "requires_key": True, "supports_local": False, "default_model": "gemini-2.5-flash"},
    {"id": "ollama", "name": "Ollama (Local)", "requires_key": False, "supports_local": True, "default_model": "llama3.2"},
    {"id": "openai_compatible", "name": "OpenAI-Compatible", "requires_key": True, "supports_local": True, "default_model": "gpt-4o-mini"},
]


def _conn_dict(row: ModelConnection) -> dict:
    # NEVER return secret_id contents or decrypted credentials.
    return {
        "id": row.id,
        "organization_id": row.organization_id,
        "project_id": row.project_id,
        "name": row.name,
        "provider": row.provider,
        "model": row.model,
        "base_url": row.base_url,
        "has_credentials": row.secret_id is not None,
        "is_default": row.is_default,
        "config": row.config,
        "last_tested_at": row.last_tested_at,
        "last_status": row.last_status,
        "created_at": row.created_at,
    }


@router.get("/providers")
async def list_providers():
    return SUPPORTED_PROVIDERS


@router.get("/models/connections")
async def list_model_connections(
    project_id: str | None = None,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    stmt = select(ModelConnection).where(ModelConnection.organization_id == org.id)
    if project_id:
        await get_project_in_org(db, org, project_id)
        stmt = stmt.where((ModelConnection.project_id == project_id) | (ModelConnection.project_id.is_(None)))
    rows = (await db.scalars(stmt.order_by(ModelConnection.created_at.desc()))).all()
    return [_conn_dict(r) for r in rows]


@router.post("/models/connections", status_code=201)
async def create_model_connection(
    payload: ModelConnectionCreate,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("admin")),
    db: AsyncSession = Depends(get_db),
):
    user, org, _ = ctx
    if payload.project_id:
        await get_project_in_org(db, org, payload.project_id)

    secret_id: str | None = None
    if payload.api_key:
        secret = EncryptedSecret(
            organization_id=org.id,
            project_id=payload.project_id,
            name=f"model-{payload.name}-{datetime.now(timezone.utc).timestamp()}",
            envelope_ciphertext=encrypt_secret(payload.api_key),
            created_by=user.id,
        )
        db.add(secret)
        await db.flush()
        secret_id = secret.id

    if payload.is_default:
        existing_defaults = (await db.scalars(
            select(ModelConnection).where(ModelConnection.organization_id == org.id, ModelConnection.is_default.is_(True))
        )).all()
        for d in existing_defaults:
            d.is_default = False

    row = ModelConnection(
        organization_id=org.id,
        project_id=payload.project_id,
        name=payload.name,
        provider=payload.provider,
        model=payload.model,
        base_url=payload.base_url,
        secret_id=secret_id,
        is_default=payload.is_default,
        config=payload.config,
    )
    db.add(row)
    await record_audit_log(
        db, organization_id=org.id, actor_user_id=user.id,
        action="model_connection.created", resource_type="model_connection", resource_id=row.id,
        metadata={"provider": payload.provider, "model": payload.model},
    )
    await db.commit()
    await db.refresh(row)
    return _conn_dict(row)


@router.delete("/models/connections/{connection_id}", status_code=204)
async def delete_model_connection(
    connection_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("admin")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    row = await db.get(ModelConnection, connection_id)
    if not row or row.organization_id != org.id:
        raise HTTPException(404, "Model connection not found")
    await db.delete(row)
    await db.commit()
    return Response(status_code=204)


@router.post("/providers/test")
async def test_provider_connection(
    payload: ProviderTestIn,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("developer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    provider_kind = payload.provider or "mock"
    base_url = payload.base_url
    api_key = payload.api_key
    conn: ModelConnection | None = None

    if payload.connection_id:
        conn = await db.get(ModelConnection, payload.connection_id)
        if not conn or conn.organization_id != org.id:
            raise HTTPException(404, "Model connection not found")
        provider_kind = conn.provider
        base_url = conn.base_url
        if conn.secret_id:
            sec = await db.get(EncryptedSecret, conn.secret_id)
            if sec:
                api_key = decrypt_secret(sec.envelope_ciphertext)

    if provider_kind == "mock":
        adapter = MockProvider()
    elif provider_kind in {"openai", "openai_compatible"}:
        if not api_key:
            raise HTTPException(422, "API key is required to test this provider")
        adapter = OpenAICompatibleProvider(api_key=api_key, base_url=base_url or "https://api.openai.com/v1")
    elif provider_kind == "anthropic":
        if not api_key:
            raise HTTPException(422, "Anthropic API key is required")
        adapter = AnthropicProvider(api_key=api_key, base_url=base_url or "https://api.anthropic.com/v1")
    elif provider_kind == "gemini":
        if not api_key:
            raise HTTPException(422, "Gemini API key is required")
        adapter = GeminiProvider(api_key=api_key, base_url=base_url or "https://generativelanguage.googleapis.com/v1beta")
    elif provider_kind == "ollama":
        adapter = OllamaProvider(base_url=base_url or "http://localhost:11434")
    else:
        raise HTTPException(422, f"Unsupported provider '{provider_kind}'")

    health = await adapter.health_check()
    if conn:
        conn.last_tested_at = datetime.now(timezone.utc)
        conn.last_status = "healthy" if health.get("ok") else "unreachable"
        await db.commit()
    return health
