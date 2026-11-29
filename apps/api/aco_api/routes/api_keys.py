from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aco_api.db import get_db
from aco_api.dependencies import get_project_in_org, require_org_context
from aco_api.models import ApiKey, Organization, OrganizationMember, User
from aco_api.schemas import ApiKeyCreate
from aco_api.security import token_hash
from aco_api.services.audit import record_audit_log

router = APIRouter(prefix="/api/v1/api-keys", tags=["api-keys"])
ALLOWED_SCOPES = {"executions:read", "executions:write", "memory:read", "memory:write"}


@router.get("")
async def list_api_keys(
    project_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    await get_project_in_org(db, org, project_id)
    rows = (await db.scalars(
        select(ApiKey).where(ApiKey.project_id == project_id, ApiKey.organization_id == org.id).order_by(ApiKey.created_at.desc())
    )).all()
    return [
        {
            "id": k.id,
            "name": k.name,
            "prefix": k.prefix,
            "scopes": k.scopes,
            "created_at": k.created_at,
            "last_used_at": k.last_used_at,
            "expires_at": k.expires_at,
            "revoked": k.revoked_at is not None,
        }
        for k in rows
    ]


@router.post("", status_code=201)
async def create_api_key(
    payload: ApiKeyCreate,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("developer")),
    db: AsyncSession = Depends(get_db),
):
    user, org, _ = ctx
    await get_project_in_org(db, org, payload.project_id)
    if not set(payload.scopes).issubset(ALLOWED_SCOPES):
        raise HTTPException(422, f"Unsupported API key scope. Allowed: {sorted(ALLOWED_SCOPES)}")
    raw = "aco_live_" + secrets.token_urlsafe(36)
    expires = (
        datetime.now(timezone.utc) + timedelta(days=payload.expires_in_days)
        if payload.expires_in_days
        else None
    )
    row = ApiKey(
        organization_id=org.id,
        project_id=payload.project_id,
        created_by=user.id,
        name=payload.name,
        prefix=raw[:16],
        key_hash=token_hash(raw),
        scopes=payload.scopes,
        expires_at=expires,
    )
    db.add(row)
    await record_audit_log(
        db, organization_id=org.id, actor_user_id=user.id,
        action="api_key.created", resource_type="api_key", resource_id=row.id,
        metadata={"prefix": row.prefix, "scopes": row.scopes},
    )
    await db.commit()
    await db.refresh(row)
    return {
        "id": row.id,
        "name": row.name,
        "prefix": row.prefix,
        "key": raw,
        "scopes": row.scopes,
        "expires_at": row.expires_at,
        "created_at": row.created_at,
        "warning": "Copy this key now. It will not be shown again.",
    }


@router.post("/{key_id}/rotate", status_code=201)
async def rotate_api_key(
    key_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("developer")),
    db: AsyncSession = Depends(get_db),
):
    user, org, _ = ctx
    old = await db.get(ApiKey, key_id)
    if not old or old.organization_id != org.id:
        raise HTTPException(404, "API key not found")
    if old.revoked_at is not None:
        raise HTTPException(409, "Cannot rotate a revoked API key")

    now = datetime.now(timezone.utc)
    old.revoked_at = now
    raw = "aco_live_" + secrets.token_urlsafe(36)
    new_row = ApiKey(
        organization_id=org.id,
        project_id=old.project_id,
        created_by=user.id,
        name=old.name,
        prefix=raw[:16],
        key_hash=token_hash(raw),
        scopes=list(old.scopes or []),
        rotated_from_id=old.id,
        expires_at=old.expires_at,
    )
    db.add(new_row)
    await record_audit_log(
        db, organization_id=org.id, actor_user_id=user.id,
        action="api_key.rotated", resource_type="api_key", resource_id=new_row.id,
        metadata={"rotated_from": old.id},
    )
    await db.commit()
    await db.refresh(new_row)
    return {
        "id": new_row.id,
        "name": new_row.name,
        "prefix": new_row.prefix,
        "key": raw,
        "scopes": new_row.scopes,
        "created_at": new_row.created_at,
        "warning": "Previous key was revoked. Copy this rotated key now.",
    }


@router.delete("/{key_id}", status_code=204)
async def revoke_api_key(
    key_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("developer")),
    db: AsyncSession = Depends(get_db),
):
    user, org, _ = ctx
    row = await db.get(ApiKey, key_id)
    if not row or row.organization_id != org.id:
        raise HTTPException(404, "API key not found")
    row.revoked_at = datetime.now(timezone.utc)
    await record_audit_log(
        db, organization_id=org.id, actor_user_id=user.id,
        action="api_key.revoked", resource_type="api_key", resource_id=row.id,
    )
    await db.commit()
    return Response(status_code=204)
