from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aco_api.db import get_db
from aco_api.dependencies import get_project_in_org, require_org_context
from aco_api.models import AgentRecord, AgentVersion, Organization, OrganizationMember, User
from aco_api.schemas import AgentTestIn, ConfigCreate, ConfigUpdate
from aco_api.services.audit import record_audit_log
from aco_api.services.runtime_bridge import agent_from_record, build_provider_registry, build_tool_registry

router = APIRouter(prefix="/api/v1", tags=["agents"])


def _agent_dict(row: AgentRecord) -> dict:
    return {
        "id": row.id,
        "organization_id": row.organization_id,
        "project_id": row.project_id,
        "name": row.name,
        "role": row.role,
        "current_version": row.current_version,
        "status": row.status,
        "config": row.config,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


@router.get("/projects/{project_id}/agents")
async def list_agents(
    project_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    await get_project_in_org(db, org, project_id)
    rows = (await db.scalars(
        select(AgentRecord).where(AgentRecord.project_id == project_id).order_by(AgentRecord.created_at.desc())
    )).all()
    return [_agent_dict(r) for r in rows]


@router.post("/projects/{project_id}/agents", status_code=201)
async def create_agent(
    project_id: str,
    payload: ConfigCreate,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("developer")),
    db: AsyncSession = Depends(get_db),
):
    user, org, _ = ctx
    await get_project_in_org(db, org, project_id)
    config = dict(payload.config)
    config.setdefault("provider", "mock")
    config.setdefault("model", "mock-model")
    config.setdefault("instructions", "Complete the assigned task accurately and concisely.")
    config.setdefault("temperature", 0.2)
    config.setdefault("allowed_tools", [])
    config.setdefault("permissions", ["tool:execute"])
    config.setdefault("max_tool_calls", 5)
    config.setdefault("timeout_seconds", 60.0)
    config.setdefault("max_retries", 1)
    config.setdefault("memory_enabled", True)

    row = AgentRecord(
        organization_id=org.id,
        project_id=project_id,
        name=payload.name,
        role=payload.role or "General assistant",
        config=config,
    )
    db.add(row)
    await db.flush()
    db.add(AgentVersion(
        organization_id=org.id,
        agent_id=row.id,
        version=1,
        config=config,
        created_by=user.id,
    ))
    await record_audit_log(
        db, organization_id=org.id, actor_user_id=user.id,
        action="agent.created", resource_type="agent", resource_id=row.id,
    )
    await db.commit()
    await db.refresh(row)
    return _agent_dict(row)


@router.get("/agents/{agent_id}")
async def get_agent(
    agent_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    row = await db.get(AgentRecord, agent_id)
    if not row or row.organization_id != org.id:
        raise HTTPException(404, "Agent not found")
    return _agent_dict(row)


@router.patch("/agents/{agent_id}")
async def update_agent(
    agent_id: str,
    payload: ConfigUpdate,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("developer")),
    db: AsyncSession = Depends(get_db),
):
    user, org, _ = ctx
    row = await db.get(AgentRecord, agent_id)
    if not row or row.organization_id != org.id:
        raise HTTPException(404, "Agent not found")
    values = payload.model_dump(exclude_unset=True)
    if values.get("name") is not None:
        row.name = values["name"]
    if values.get("role") is not None:
        row.role = values["role"]
    if values.get("config") is not None:
        row.config = values["config"]
        row.current_version += 1
        db.add(AgentVersion(
            organization_id=org.id,
            agent_id=row.id,
            version=row.current_version,
            config=row.config,
            created_by=user.id,
        ))
    await db.commit()
    await db.refresh(row)
    return _agent_dict(row)


@router.delete("/agents/{agent_id}", status_code=204)
async def delete_agent(
    agent_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("developer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    row = await db.get(AgentRecord, agent_id)
    if not row or row.organization_id != org.id:
        raise HTTPException(404, "Agent not found")
    await db.delete(row)
    await db.commit()
    return Response(status_code=204)


@router.post("/agents/{agent_id}/test")
async def test_agent(
    agent_id: str,
    payload: AgentTestIn,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("developer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    row = await db.get(AgentRecord, agent_id)
    if not row or row.organization_id != org.id:
        raise HTTPException(404, "Agent not found")
    providers = await build_provider_registry(db, organization_id=org.id, project_id=row.project_id)
    tools = await build_tool_registry(db, organization_id=org.id, project_id=row.project_id)
    agent = agent_from_record(row)
    try:
        result = await agent.run(
            payload.input,
            providers=providers,
            tools=tools,
            context=payload.context,
            permissions=set(agent.config.permissions),
        )
        return result.model_dump(mode="json")
    except Exception as exc:
        raise HTTPException(400, f"Agent test failed: {type(exc).__name__}: {exc}") from exc
