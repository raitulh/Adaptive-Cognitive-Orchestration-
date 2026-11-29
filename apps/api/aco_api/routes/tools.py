from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aco_api.db import get_db
from aco_api.dependencies import get_project_in_org, require_org_context
from aco_api.models import Organization, OrganizationMember, ToolRecord, ToolVersion, User
from aco_api.schemas import ToolCreate, ToolTestIn
from aco_api.services.runtime_bridge import build_tool_registry

router = APIRouter(prefix="/api/v1/tools", tags=["tools"])


def _tool_dict(row: ToolRecord) -> dict:
    return {
        "id": row.id,
        "organization_id": row.organization_id,
        "project_id": row.project_id,
        "name": row.name,
        "description": row.description,
        "kind": row.kind,
        "version": row.version,
        "input_schema": row.input_schema,
        "output_schema": row.output_schema,
        "permission_scope": row.permission_scope,
        "requires_approval": row.requires_approval,
        "is_builtin": row.is_builtin,
        "created_at": row.created_at,
    }


@router.get("")
async def list_tools(
    project_id: str | None = None,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    registry = await build_tool_registry(db, organization_id=org.id, project_id=project_id)
    builtins = [
        {
            "id": f"builtin:{t.name}",
            "name": t.name,
            "description": t.description,
            "kind": "builtin",
            "version": t.version,
            "input_schema": t.parameters,
            "permission_scope": t.required_permission,
            "requires_approval": t.requires_approval,
            "is_builtin": True,
        }
        for t in registry.list_tools()
        if "builtin" in t.tags
    ]
    stmt = select(ToolRecord).where(ToolRecord.organization_id == org.id)
    if project_id:
        await get_project_in_org(db, org, project_id)
        stmt = stmt.where((ToolRecord.project_id == project_id) | (ToolRecord.project_id.is_(None)))
    custom = (await db.scalars(stmt.order_by(ToolRecord.created_at.desc()))).all()
    return {"builtins": builtins, "custom": [_tool_dict(c) for c in custom]}


@router.post("", status_code=201)
async def create_tool(
    payload: ToolCreate,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("developer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    if payload.project_id:
        await get_project_in_org(db, org, payload.project_id)
    row = ToolRecord(
        organization_id=org.id,
        project_id=payload.project_id,
        name=payload.name,
        description=payload.description,
        kind=payload.kind,
        version=payload.version,
        input_schema=payload.input_schema,
        output_schema=payload.output_schema,
        permission_scope=payload.permission_scope,
        requires_approval=payload.requires_approval,
        config=payload.config,
        is_builtin=False,
    )
    db.add(row)
    await db.flush()
    db.add(ToolVersion(
        organization_id=org.id,
        tool_id=row.id,
        version=row.version,
        input_schema=row.input_schema,
        output_schema=row.output_schema,
        config=row.config,
    ))
    await db.commit()
    await db.refresh(row)
    return _tool_dict(row)


@router.post("/{tool_ref}/test")
async def test_tool(
    tool_ref: str,
    payload: ToolTestIn,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("developer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    registry = await build_tool_registry(db, organization_id=org.id)
    tool_name = tool_ref.removeprefix("builtin:")
    try:
        output = await registry.invoke(
            tool_name,
            payload.arguments,
            set(payload.permissions),
            approved=payload.approved,
        )
        return {"tool": tool_name, "status": "completed", "output": output}
    except Exception as exc:
        raise HTTPException(400, f"Tool execution error: {type(exc).__name__}: {exc}") from exc


@router.delete("/{tool_id}", status_code=204)
async def delete_tool(
    tool_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("developer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    row = await db.get(ToolRecord, tool_id)
    if not row or row.organization_id != org.id:
        raise HTTPException(404, "Tool not found")
    await db.delete(row)
    await db.commit()
    return Response(status_code=204)
