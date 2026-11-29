from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aco_api.db import get_db
from aco_api.dependencies import get_project_in_org, require_org_context
from aco_api.models import (
    AgentRecord,
    CoordinationEvent,
    DelegationRecord,
    Execution,
    OrchestrationTopology,
    OrchestratorRecord,
    OrchestratorRelationship,
    OrchestratorVersion,
    Organization,
    OrganizationMember,
    User,
)
from aco_api.schemas import ConfigCreate, ConfigUpdate
from aco_api.services.audit import record_audit_log

router = APIRouter(prefix="/api/v1", tags=["orchestrators"])


class TopologyCreateIn(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    strategy: str = "hierarchical"
    root_orchestrator_id: str | None = None
    graph_json: dict = Field(default_factory=dict)


def _orchestrator_dict(row: OrchestratorRecord) -> dict:
    return {
        "id": row.id,
        "organization_id": row.organization_id,
        "project_id": row.project_id,
        "parent_orchestrator_id": row.parent_orchestrator_id,
        "name": row.name,
        "strategy": row.strategy,
        "current_version": row.current_version,
        "status": row.status,
        "config": row.config,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


@router.get("/projects/{project_id}/orchestrators")
async def list_orchestrators(
    project_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    await get_project_in_org(db, org, project_id)
    rows = (await db.scalars(
        select(OrchestratorRecord).where(OrchestratorRecord.project_id == project_id).order_by(OrchestratorRecord.created_at.desc())
    )).all()
    return [_orchestrator_dict(r) for r in rows]


@router.post("/projects/{project_id}/orchestrators", status_code=201)
async def create_orchestrator(
    project_id: str,
    payload: ConfigCreate,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("developer")),
    db: AsyncSession = Depends(get_db),
):
    user, org, _ = ctx
    await get_project_in_org(db, org, project_id)
    config = dict(payload.config)
    agent_ids = list(config.get("agent_ids", []))
    child_ids = list(config.get("child_orchestrator_ids", []))
    if not agent_ids and not child_ids:
        raise HTTPException(422, "config.agent_ids or config.child_orchestrator_ids must be non-empty")
    if agent_ids:
        agents = (await db.scalars(
            select(AgentRecord).where(AgentRecord.project_id == project_id, AgentRecord.id.in_(agent_ids))
        )).all()
        if len(agents) != len(set(agent_ids)):
            raise HTTPException(422, "One or more agent_ids do not belong to this project")
    if payload.parent_orchestrator_id:
        parent = await db.get(OrchestratorRecord, payload.parent_orchestrator_id)
        if not parent or parent.project_id != project_id:
            raise HTTPException(422, "Parent orchestrator not found in project")

    final_cfg = {
        **config,
        "agent_ids": agent_ids,
        "child_orchestrator_ids": child_ids,
        "max_concurrency": config.get("max_concurrency", 4),
        "adaptive": config.get("adaptive", True),
        "delegation_enabled": config.get("delegation_enabled", True),
        "failure_policy": config.get("failure_policy", "fail_fast"),
    }
    row = OrchestratorRecord(
        organization_id=org.id,
        project_id=project_id,
        parent_orchestrator_id=payload.parent_orchestrator_id,
        name=payload.name,
        strategy=payload.strategy or "adaptive",
        config=final_cfg,
    )
    db.add(row)
    await db.flush()
    db.add(OrchestratorVersion(
        organization_id=org.id,
        orchestrator_id=row.id,
        version=1,
        strategy=row.strategy,
        config=final_cfg,
        created_by=user.id,
    ))
    if payload.parent_orchestrator_id:
        db.add(OrchestratorRelationship(
            organization_id=org.id,
            project_id=project_id,
            parent_orchestrator_id=payload.parent_orchestrator_id,
            child_orchestrator_id=row.id,
            relation_type="delegates_to",
        ))
    await record_audit_log(
        db, organization_id=org.id, actor_user_id=user.id,
        action="orchestrator.created", resource_type="orchestrator", resource_id=row.id,
    )
    await db.commit()
    await db.refresh(row)
    return _orchestrator_dict(row)


@router.get("/orchestrators/{orchestrator_id}")
async def get_orchestrator(
    orchestrator_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    row = await db.get(OrchestratorRecord, orchestrator_id)
    if not row or row.organization_id != org.id:
        raise HTTPException(404, "Orchestrator not found")
    return _orchestrator_dict(row)


@router.patch("/orchestrators/{orchestrator_id}")
async def update_orchestrator(
    orchestrator_id: str,
    payload: ConfigUpdate,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("developer")),
    db: AsyncSession = Depends(get_db),
):
    user, org, _ = ctx
    row = await db.get(OrchestratorRecord, orchestrator_id)
    if not row or row.organization_id != org.id:
        raise HTTPException(404, "Orchestrator not found")
    values = payload.model_dump(exclude_unset=True)
    if values.get("name") is not None:
        row.name = values["name"]
    if values.get("strategy") is not None:
        row.strategy = values["strategy"]
    if "parent_orchestrator_id" in values:
        if values["parent_orchestrator_id"] == orchestrator_id:
            raise HTTPException(422, "Orchestrator cannot be its own parent")
        row.parent_orchestrator_id = values["parent_orchestrator_id"]
    if values.get("config") is not None:
        agent_ids = values["config"].get("agent_ids", row.config.get("agent_ids", []))
        if agent_ids:
            agents = (await db.scalars(
                select(AgentRecord).where(AgentRecord.project_id == row.project_id, AgentRecord.id.in_(agent_ids))
            )).all()
            if len(agents) != len(set(agent_ids)):
                raise HTTPException(422, "Invalid agent_ids")
        row.config = values["config"]
    row.current_version += 1
    db.add(OrchestratorVersion(
        organization_id=org.id,
        orchestrator_id=row.id,
        version=row.current_version,
        strategy=row.strategy,
        config=row.config,
        created_by=user.id,
    ))
    await db.commit()
    await db.refresh(row)
    return _orchestrator_dict(row)


@router.delete("/orchestrators/{orchestrator_id}", status_code=204)
async def delete_orchestrator(
    orchestrator_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("developer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    row = await db.get(OrchestratorRecord, orchestrator_id)
    if not row or row.organization_id != org.id:
        raise HTTPException(404, "Orchestrator not found")
    await db.delete(row)
    await db.commit()
    return Response(status_code=204)


@router.get("/projects/{project_id}/topologies")
async def get_project_topologies(
    project_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    await get_project_in_org(db, org, project_id)
    orchs = (await db.scalars(select(OrchestratorRecord).where(OrchestratorRecord.project_id == project_id))).all()
    agents = (await db.scalars(select(AgentRecord).where(AgentRecord.project_id == project_id))).all()
    saved = (await db.scalars(
        select(OrchestrationTopology)
        .where(OrchestrationTopology.project_id == project_id)
        .order_by(OrchestrationTopology.created_at.desc())
    )).all()

    nodes = [
        {"id": "meta-root", "kind": "meta_orchestrator", "label": "ACO Meta-Orchestrator", "strategy": "adaptive"},
        *[
            {
                "id": f"orch:{o.id}",
                "raw_id": o.id,
                "kind": "orchestrator",
                "label": o.name,
                "strategy": o.strategy,
                "status": o.status,
            }
            for o in orchs
        ],
        *[
            {
                "id": f"agent:{a.id}",
                "raw_id": a.id,
                "kind": "agent",
                "label": a.name,
                "role": a.role,
            }
            for a in agents
        ],
    ]
    edges: list[dict] = []
    for o in orchs:
        if o.parent_orchestrator_id:
            edges.append({"source": f"orch:{o.parent_orchestrator_id}", "target": f"orch:{o.id}", "relation": "delegates_to"})
        else:
            edges.append({"source": "meta-root", "target": f"orch:{o.id}", "relation": "orchestrates"})
        for aid in (o.config or {}).get("agent_ids", []):
            edges.append({"source": f"orch:{o.id}", "target": f"agent:{aid}", "relation": "owns"})
        for cid in (o.config or {}).get("child_orchestrator_ids", []):
            edges.append({"source": f"orch:{o.id}", "target": f"orch:{cid}", "relation": "delegates_to"})

    return {
        "live_graph": {"nodes": nodes, "edges": edges},
        "saved_topologies": [
            {
                "id": t.id,
                "name": t.name,
                "strategy": t.strategy,
                "root_orchestrator_id": t.root_orchestrator_id,
                "graph_json": t.graph_json,
                "created_at": t.created_at,
            }
            for t in saved
        ],
    }


@router.post("/projects/{project_id}/topologies", status_code=201)
async def create_project_topology(
    project_id: str,
    payload: TopologyCreateIn,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("developer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    await get_project_in_org(db, org, project_id)
    row = OrchestrationTopology(
        organization_id=org.id,
        project_id=project_id,
        name=payload.name,
        strategy=payload.strategy,
        root_orchestrator_id=payload.root_orchestrator_id,
        graph_json=payload.graph_json,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return {
        "id": row.id,
        "name": row.name,
        "strategy": row.strategy,
        "root_orchestrator_id": row.root_orchestrator_id,
        "graph_json": row.graph_json,
        "created_at": row.created_at,
    }


@router.get("/projects/{project_id}/coordination-events")
async def list_coordination_events(
    project_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    await get_project_in_org(db, org, project_id)
    exec_ids = list(
        (await db.scalars(select(Execution.id).where(Execution.project_id == project_id).limit(100))).all()
    )
    if not exec_ids:
        return {"events": [], "delegations": []}
    events = (
        await db.scalars(
            select(CoordinationEvent)
            .where(CoordinationEvent.execution_id.in_(exec_ids))
            .order_by(CoordinationEvent.created_at.desc())
            .limit(50)
        )
    ).all()
    delegations = (
        await db.scalars(
            select(DelegationRecord)
            .where(DelegationRecord.execution_id.in_(exec_ids))
            .order_by(DelegationRecord.created_at.desc())
            .limit(50)
        )
    ).all()
    return {
        "events": [
            {
                "id": e.id,
                "execution_id": e.execution_id,
                "orchestrator_id": e.orchestrator_id,
                "event_type": e.event_type,
                "conflict_resolution_mode": e.conflict_resolution_mode,
                "detail": e.detail,
                "created_at": e.created_at,
            }
            for e in events
        ],
        "delegations": [
            {
                "id": d.id,
                "execution_id": d.execution_id,
                "from_orchestrator_id": d.from_orchestrator_id,
                "to_orchestrator_id": d.to_orchestrator_id,
                "task_summary": d.task_summary,
                "status": d.status,
                "created_at": d.created_at,
            }
            for d in delegations
        ],
    }
