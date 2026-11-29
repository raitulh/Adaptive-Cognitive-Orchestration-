from __future__ import annotations

from aco.graph import DAG
from aco.models import Workflow as RuntimeWorkflow
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aco_api.db import get_db
from aco_api.dependencies import get_project_in_org, require_org_context
from aco_api.models import (
    Execution,
    JobQueueRecord,
    Organization,
    OrganizationMember,
    User,
    WorkflowEdgeRecord,
    WorkflowNodeRecord,
    WorkflowRecord,
    WorkflowVersion,
)
from aco_api.schemas import WorkflowCreate, WorkflowExecuteIn, WorkflowUpdate
from aco_api.services.events_bus import event_hub, record_execution_event_with_outbox

router = APIRouter(prefix="/api/v1", tags=["workflows"])


def _workflow_dict(row: WorkflowRecord) -> dict:
    return {
        "id": row.id,
        "organization_id": row.organization_id,
        "project_id": row.project_id,
        "name": row.name,
        "description": row.description,
        "version": row.version,
        "is_active": row.is_active,
        "definition": row.definition,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


async def _persist_version_graph(
    db: AsyncSession,
    *,
    organization_id: str,
    workflow: WorkflowRecord,
    user_id: str,
) -> None:
    wv = WorkflowVersion(
        organization_id=organization_id,
        workflow_id=workflow.id,
        version=workflow.version,
        definition=workflow.definition,
        created_by=user_id,
    )
    db.add(wv)
    await db.flush()
    for idx, node in enumerate(workflow.definition.get("nodes", [])):
        if not isinstance(node, dict):
            continue
        pos = node.get("position") or {}
        db.add(WorkflowNodeRecord(
            organization_id=organization_id,
            workflow_version_id=wv.id,
            node_key=str(node.get("id", f"node-{idx}")),
            name=str(node.get("name", f"Node {idx+1}")),
            node_type=str(node.get("node_type", "agent")),
            agent_id=node.get("agent_id") or None,
            orchestrator_id=node.get("orchestrator_id") or None,
            position_x=float(pos.get("x", idx * 220)),
            position_y=float(pos.get("y", 80)),
            config=node,
        ))
        for dep in node.get("depends_on", []):
            db.add(WorkflowEdgeRecord(
                organization_id=organization_id,
                workflow_version_id=wv.id,
                source_node_key=str(dep),
                target_node_key=str(node.get("id", f"node-{idx}")),
                operator="always",
            ))
    for edge in workflow.definition.get("edges", []):
        if isinstance(edge, dict):
            db.add(WorkflowEdgeRecord(
                organization_id=organization_id,
                workflow_version_id=wv.id,
                source_node_key=str(edge.get("source_node_id", "")),
                target_node_key=str(edge.get("target_node_id", "")),
                operator=str(edge.get("operator", "always")),
                value=str(edge.get("value", "")),
            ))


@router.get("/projects/{project_id}/workflows")
async def list_workflows(
    project_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    await get_project_in_org(db, org, project_id)
    rows = (await db.scalars(
        select(WorkflowRecord).where(WorkflowRecord.project_id == project_id).order_by(WorkflowRecord.updated_at.desc())
    )).all()
    return [_workflow_dict(r) for r in rows]


@router.post("/projects/{project_id}/workflows", status_code=201)
async def create_workflow(
    project_id: str,
    payload: WorkflowCreate,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("developer")),
    db: AsyncSession = Depends(get_db),
):
    user, org, _ = ctx
    await get_project_in_org(db, org, project_id)
    row = WorkflowRecord(
        organization_id=org.id,
        project_id=project_id,
        name=payload.name,
        description=payload.description,
        definition=payload.definition,
    )
    db.add(row)
    await db.flush()
    await _persist_version_graph(db, organization_id=org.id, workflow=row, user_id=user.id)
    await db.commit()
    await db.refresh(row)
    return _workflow_dict(row)


@router.get("/workflows/{workflow_id}")
async def get_workflow(
    workflow_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    row = await db.get(WorkflowRecord, workflow_id)
    if not row or row.organization_id != org.id:
        raise HTTPException(404, "Workflow not found")
    return _workflow_dict(row)


@router.get("/workflows/{workflow_id}/versions")
async def list_workflow_versions(
    workflow_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    row = await db.get(WorkflowRecord, workflow_id)
    if not row or row.organization_id != org.id:
        raise HTTPException(404, "Workflow not found")
    versions = (await db.scalars(
        select(WorkflowVersion).where(WorkflowVersion.workflow_id == workflow_id).order_by(WorkflowVersion.version.desc())
    )).all()
    return [{"id": v.id, "version": v.version, "definition": v.definition, "created_at": v.created_at} for v in versions]


@router.patch("/workflows/{workflow_id}")
async def update_workflow(
    workflow_id: str,
    payload: WorkflowUpdate,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("developer")),
    db: AsyncSession = Depends(get_db),
):
    user, org, _ = ctx
    row = await db.get(WorkflowRecord, workflow_id)
    if not row or row.organization_id != org.id:
        raise HTTPException(404, "Workflow not found")
    values = payload.model_dump(exclude_unset=True)
    if values.get("name") is not None:
        row.name = values["name"]
    if values.get("description") is not None:
        row.description = values["description"]
    if values.get("definition") is not None:
        row.definition = values["definition"]
        row.version += 1
        await _persist_version_graph(db, organization_id=org.id, workflow=row, user_id=user.id)
    await db.commit()
    await db.refresh(row)
    return _workflow_dict(row)


@router.post("/workflows/{workflow_id}/validate")
async def validate_workflow(
    workflow_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    row = await db.get(WorkflowRecord, workflow_id)
    if not row or row.organization_id != org.id:
        raise HTTPException(404, "Workflow not found")
    try:
        workflow = RuntimeWorkflow.model_validate({"id": row.id, "name": row.name, "version": row.version, **row.definition})
        dag = DAG(workflow)
        return {
            "valid": True,
            "version": row.version,
            "node_count": len(workflow.nodes),
            "levels": [[n.id for n in lvl] for lvl in dag.levels],
            "execution_order": [node.id for node in dag.topological_order()],
        }
    except Exception as exc:
        return {"valid": False, "version": row.version, "error": str(exc)}


@router.post("/workflows/{workflow_id}/execute", status_code=202)
async def execute_workflow(
    workflow_id: str,
    payload: WorkflowExecuteIn,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("developer")),
    db: AsyncSession = Depends(get_db),
):
    user, org, _ = ctx
    row = await db.get(WorkflowRecord, workflow_id)
    if not row or row.organization_id != org.id:
        raise HTTPException(404, "Workflow not found")
    try:
        workflow = RuntimeWorkflow.model_validate({"id": row.id, "name": row.name, "version": row.version, **row.definition})
        DAG(workflow)
    except Exception as exc:
        raise HTTPException(422, f"Workflow DAG is invalid: {exc}") from exc

    execution = Execution(
        organization_id=org.id,
        project_id=row.project_id,
        workflow_id=row.id,
        workflow_version=row.version,
        requested_by=user.id,
        trigger_type="workflow",
        input_text=payload.input or f"Execute workflow {row.name} (v{row.version})",
        status="queued",
        strategy="workflow",
        extra_metadata={"workflow_snapshot": row.definition},
    )
    db.add(execution)
    await db.flush()
    db.add(JobQueueRecord(
        organization_id=org.id,
        execution_id=execution.id,
        job_type="workflow",
        priority=5,
        payload={"workflow_id": row.id, "version": row.version},
    ))
    await record_execution_event_with_outbox(
        db,
        organization_id=org.id,
        execution_id=execution.id,
        event_type="execution.queued",
        message=f"Workflow '{row.name}' v{row.version} queued",
        payload={"workflow_id": row.id, "version": row.version},
    )
    await db.commit()
    await event_hub.publish_stream_job(execution.id, org.id, {"workflow_id": row.id})
    await db.refresh(execution)
    return {
        "id": execution.id,
        "project_id": execution.project_id,
        "workflow_id": execution.workflow_id,
        "workflow_version": execution.workflow_version,
        "status": execution.status,
        "strategy": execution.strategy,
        "input": execution.input_text,
        "created_at": execution.created_at,
    }


@router.delete("/workflows/{workflow_id}", status_code=204)
async def delete_workflow(
    workflow_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("developer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    row = await db.get(WorkflowRecord, workflow_id)
    if not row or row.organization_id != org.id:
        raise HTTPException(404, "Workflow not found")
    await db.delete(row)
    await db.commit()
    return Response(status_code=204)
