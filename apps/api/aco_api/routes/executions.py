from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone

from aco.errors import InvalidStateTransitionError
from aco.state_machine import validate_execution_transition
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aco_api.db import get_db
from aco_api.dependencies import get_project_in_org, require_org_context
from aco_api.models import (
    Execution,
    ExecutionCheckpoint,
    ExecutionEventRecord,
    ExecutionResultRecord,
    ExecutionStep,
    ExecutionTask,
    JobQueueRecord,
    OrchestratorRecord,
    Organization,
    OrganizationMember,
    User,
    WorkflowRecord,
)
from aco_api.schemas import ExecutionApproveIn, ExecutionCreate
from aco_api.services.events_bus import event_hub, record_execution_event_with_outbox

router = APIRouter(prefix="/api/v1/executions", tags=["executions"])


def _execution_dict(row: Execution) -> dict:
    return {
        "id": row.id,
        "organization_id": row.organization_id,
        "project_id": row.project_id,
        "orchestrator_id": row.orchestrator_id,
        "workflow_id": row.workflow_id,
        "workflow_version": row.workflow_version,
        "trigger_type": row.trigger_type,
        "input": row.input_text,
        "idempotency_key": row.idempotency_key,
        "status": row.status,
        "version": row.version,
        "fencing_token": row.fencing_token,
        "worker_id": row.worker_id,
        "lease_expires_at": row.lease_expires_at,
        "strategy": row.strategy,
        "output": row.output_text,
        "error": row.error,
        "attempt_count": row.attempt_count,
        "total_tokens": row.total_tokens,
        "estimated_cost_usd": row.estimated_cost_usd,
        "duration_ms": row.duration_ms,
        "approved_nodes": row.approved_nodes,
        "created_at": row.created_at,
        "started_at": row.started_at,
        "finished_at": row.finished_at,
    }


def _event_dict(row: ExecutionEventRecord) -> dict:
    return {
        "id": row.id,
        "execution_id": row.execution_id,
        "event_type": row.event_type,
        "message": row.message,
        "trace_id": row.trace_id,
        "payload": row.payload,
        "created_at": row.created_at,
    }


@router.post("", status_code=202)
async def create_execution(
    payload: ExecutionCreate,
    request: Request,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("developer")),
    db: AsyncSession = Depends(get_db),
):
    user, org, _ = ctx
    await get_project_in_org(db, org, payload.project_id)
    if not payload.orchestrator_id and not payload.workflow_id:
        raise HTTPException(422, "Provide either orchestrator_id or workflow_id")

    workflow_row: WorkflowRecord | None = None
    if payload.orchestrator_id:
        orch = await db.scalar(select(OrchestratorRecord).where(
            OrchestratorRecord.id == payload.orchestrator_id,
            OrchestratorRecord.project_id == payload.project_id,
        ))
        if not orch:
            raise HTTPException(404, "Orchestrator not found in this project")
    if payload.workflow_id:
        workflow_row = await db.scalar(select(WorkflowRecord).where(
            WorkflowRecord.id == payload.workflow_id,
            WorkflowRecord.project_id == payload.project_id,
        ))
        if not workflow_row:
            raise HTTPException(404, "Workflow not found in this project")

    idempotency_key = request.headers.get("Idempotency-Key")
    if idempotency_key:
        if len(idempotency_key) > 120:
            raise HTTPException(422, "Idempotency-Key must be at most 120 characters")
        existing = await db.scalar(select(Execution).where(
            Execution.project_id == payload.project_id,
            Execution.idempotency_key == idempotency_key,
        ))
        if existing:
            if existing.input_text != payload.input or existing.orchestrator_id != payload.orchestrator_id:
                raise HTTPException(409, "Idempotency key was already used with a different request")
            return _execution_dict(existing)

    execution = Execution(
        organization_id=org.id,
        project_id=payload.project_id,
        orchestrator_id=payload.orchestrator_id,
        workflow_id=payload.workflow_id,
        workflow_version=workflow_row.version if workflow_row else None,
        requested_by=user.id,
        trigger_type="workflow" if workflow_row else "dashboard",
        input_text=payload.input,
        idempotency_key=idempotency_key,
        status="queued",
        version=1,
        fencing_token=0,
        extra_metadata={"workflow_snapshot": workflow_row.definition} if workflow_row else {},
    )
    db.add(execution)
    await db.flush()
    db.add(JobQueueRecord(
        organization_id=org.id,
        execution_id=execution.id,
        job_type="workflow" if workflow_row else "execute",
        priority=5,
        payload={"orchestrator_id": payload.orchestrator_id, "workflow_id": payload.workflow_id},
    ))
    await record_execution_event_with_outbox(
        db,
        organization_id=org.id,
        execution_id=execution.id,
        event_type="execution.queued",
        message="Execution queued",
        payload={},
    )
    await db.commit()
    await event_hub.publish_stream_job(execution.id, org.id, {"project_id": payload.project_id})
    await db.refresh(execution)
    return _execution_dict(execution)


@router.get("")
async def list_executions(
    project_id: str | None = None,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    stmt = select(Execution).where(Execution.organization_id == org.id)
    if project_id:
        await get_project_in_org(db, org, project_id)
        stmt = stmt.where(Execution.project_id == project_id)
    if status:
        stmt = stmt.where(Execution.status == status)
    limit = max(1, min(limit, 100))
    rows = (await db.scalars(stmt.order_by(Execution.created_at.desc()).limit(limit).offset(max(0, offset)))).all()
    return [_execution_dict(row) for row in rows]


@router.get("/{execution_id}")
async def get_execution(
    execution_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    row = await db.get(Execution, execution_id)
    if not row or row.organization_id != org.id:
        raise HTTPException(404, "Execution not found")

    tasks = (await db.scalars(
        select(ExecutionTask).where(ExecutionTask.execution_id == execution_id).order_by(ExecutionTask.created_at.asc())
    )).all()
    steps = (await db.scalars(
        select(ExecutionStep).where(ExecutionStep.execution_id == execution_id).order_by(ExecutionStep.step_index.asc())
    )).all()
    checkpoints = (await db.scalars(
        select(ExecutionCheckpoint).where(ExecutionCheckpoint.execution_id == execution_id).order_by(ExecutionCheckpoint.step_index.asc())
    )).all()
    result_rec = await db.scalar(select(ExecutionResultRecord).where(ExecutionResultRecord.execution_id == execution_id))

    data = _execution_dict(row)
    data["tasks"] = [
        {
            "id": t.id,
            "node_key": t.node_key,
            "name": t.name,
            "node_type": t.node_type,
            "agent_id": t.agent_id,
            "status": t.status,
            "attempt": t.attempt,
            "priority": t.priority,
            "fencing_token": t.fencing_token,
            "checkpoint_id": t.checkpoint_id,
            "worker_id": t.worker_id,
            "output": t.output_text,
            "error": t.error,
            "started_at": t.started_at,
            "finished_at": t.finished_at,
        }
        for t in tasks
    ]
    data["steps"] = [
        {
            "id": s.id,
            "step_index": s.step_index,
            "step_type": s.step_type,
            "actor": s.actor,
            "input_tokens": s.input_tokens,
            "output_tokens": s.output_tokens,
            "cost_usd": s.cost_usd,
            "latency_ms": s.latency_ms,
            "created_at": s.created_at,
        }
        for s in steps
    ]
    data["checkpoints"] = [
        {
            "id": c.id,
            "schema_version": c.schema_version,
            "checkpoint_type": c.checkpoint_type,
            "step_index": c.step_index,
            "completed_nodes": c.completed_nodes,
            "skipped_nodes": c.skipped_nodes,
            "failed_nodes": c.failed_nodes,
            "pending_approval_node": c.pending_approval_node,
            "object_key": c.object_key,
            "created_at": c.created_at,
        }
        for c in checkpoints
    ]
    data["evaluation"] = result_rec.evaluation_report if result_rec else None
    data["workflow_snapshot"] = (row.extra_metadata or {}).get("workflow_snapshot")
    return data


@router.get("/{execution_id}/events")
async def get_execution_events(
    execution_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    row = await db.get(Execution, execution_id)
    if not row or row.organization_id != org.id:
        raise HTTPException(404, "Execution not found")
    events = (await db.scalars(
        select(ExecutionEventRecord).where(ExecutionEventRecord.execution_id == execution_id).order_by(ExecutionEventRecord.created_at.asc())
    )).all()
    return [_event_dict(ev) for ev in events]


@router.get("/{execution_id}/logs")
async def get_execution_logs(
    execution_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    row = await db.get(Execution, execution_id)
    if not row or row.organization_id != org.id:
        raise HTTPException(404, "Execution not found")
    events = (await db.scalars(
        select(ExecutionEventRecord).where(ExecutionEventRecord.execution_id == execution_id).order_by(ExecutionEventRecord.created_at.asc())
    )).all()
    return {
        "execution_id": execution_id,
        "logs": [
            f"[{ev.created_at.isoformat()}] {ev.event_type}: {ev.message} {json.dumps(ev.payload, default=str)}"
            for ev in events
        ],
    }


@router.get("/{execution_id}/stream")
async def stream_execution_events(
    execution_id: str,
    request: Request,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    row = await db.get(Execution, execution_id)
    if not row or row.organization_id != org.id:
        raise HTTPException(404, "Execution not found")

    async def event_generator():
        seen_ids: set[str] = set()
        queue = event_hub.subscribe(execution_id)
        stop_redis = asyncio.Event()
        redis_task = asyncio.create_task(event_hub.pump_redis_events(execution_id, queue, stop_redis))
        try:
            initial = (await db.scalars(
                select(ExecutionEventRecord)
                .where(ExecutionEventRecord.execution_id == execution_id)
                .order_by(ExecutionEventRecord.created_at.asc())
            )).all()
            for ev in initial:
                seen_ids.add(ev.id)
                yield f"data: {json.dumps(_event_dict(ev), default=str)}\n\n"

            while True:
                if await request.is_disconnected():
                    break
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=1.0)
                    item_id = str(item.get("id") or "")
                    if item_id and item_id not in seen_ids:
                        seen_ids.add(item_id)
                        yield f"data: {json.dumps(item, default=str)}\n\n"
                except asyncio.TimeoutError:
                    # DB incremental tail fallback for SQLite/no-Redis cross-process workers
                    fresh_events = (await db.scalars(
                        select(ExecutionEventRecord)
                        .where(ExecutionEventRecord.execution_id == execution_id)
                        .order_by(ExecutionEventRecord.created_at.asc())
                    )).all()
                    emitted_any = False
                    for ev in fresh_events:
                        if ev.id not in seen_ids:
                            seen_ids.add(ev.id)
                            emitted_any = True
                            yield f"data: {json.dumps(_event_dict(ev), default=str)}\n\n"
                    if not emitted_any:
                        yield ": keepalive\n\n"
                await db.refresh(row)
                if row.status in {"completed", "failed", "cancelled", "timed_out"} and queue.empty():
                    # Flush any final persisted events before closing SSE stream
                    final_events = (await db.scalars(
                        select(ExecutionEventRecord)
                        .where(ExecutionEventRecord.execution_id == execution_id)
                        .order_by(ExecutionEventRecord.created_at.asc())
                    )).all()
                    for ev in final_events:
                        if ev.id not in seen_ids:
                            seen_ids.add(ev.id)
                            yield f"data: {json.dumps(_event_dict(ev), default=str)}\n\n"
                    break
        finally:
            stop_redis.set()
            redis_task.cancel()
            await asyncio.gather(redis_task, return_exceptions=True)
            event_hub.unsubscribe(execution_id, queue)

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.post("/{execution_id}/cancel")
async def cancel_execution(
    execution_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("developer")),
    db: AsyncSession = Depends(get_db),
):
    user, org, _ = ctx
    row = await db.get(Execution, execution_id)
    if not row or row.organization_id != org.id:
        raise HTTPException(404, "Execution not found")
    try:
        validate_execution_transition(row.status, "cancelled")
    except InvalidStateTransitionError as exc:
        raise HTTPException(409, str(exc)) from exc
    row.status = "cancelled"
    row.version += 1
    row.finished_at = datetime.now(timezone.utc)
    await record_execution_event_with_outbox(
        db,
        organization_id=org.id,
        execution_id=row.id,
        event_type="execution.cancelled",
        message="Execution cancelled by user",
        payload={"cancelled_by": user.id},
    )
    await db.commit()
    return _execution_dict(row)


@router.post("/{execution_id}/retry")
async def retry_execution(
    execution_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("developer")),
    db: AsyncSession = Depends(get_db),
):
    user, org, _ = ctx
    row = await db.get(Execution, execution_id)
    if not row or row.organization_id != org.id:
        raise HTTPException(404, "Execution not found")
    if row.status not in {"failed", "cancelled", "timed_out"}:
        raise HTTPException(409, "Only failed, cancelled, or timed-out executions can be retried")
    try:
        validate_execution_transition(row.status, "retrying")
        validate_execution_transition("retrying", "queued")
    except InvalidStateTransitionError as exc:
        raise HTTPException(409, str(exc)) from exc
    row.status = "queued"
    row.version += 1
    row.error = None
    row.finished_at = None
    row.lease_expires_at = None
    row.attempt_count = 0
    db.add(JobQueueRecord(
        organization_id=org.id,
        execution_id=row.id,
        job_type="retry",
        priority=10,
        payload={"retried_by": user.id},
    ))
    await record_execution_event_with_outbox(
        db,
        organization_id=org.id,
        execution_id=row.id,
        event_type="execution.retrying",
        message="Execution requeued for retry",
        payload={"retried_by": user.id},
    )
    await db.commit()
    await event_hub.publish_stream_job(row.id, org.id, {"retry": True})
    return _execution_dict(row)


@router.post("/{execution_id}/replay", status_code=202)
async def replay_execution(
    execution_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("developer")),
    db: AsyncSession = Depends(get_db),
):
    """Clone and replay an execution cleanly from its original input and snapshot."""
    user, org, _ = ctx
    source = await db.get(Execution, execution_id)
    if not source or source.organization_id != org.id:
        raise HTTPException(404, "Execution not found")
    replay_row = Execution(
        organization_id=org.id,
        project_id=source.project_id,
        orchestrator_id=source.orchestrator_id,
        workflow_id=source.workflow_id,
        workflow_version=source.workflow_version,
        environment_id=source.environment_id,
        requested_by=user.id,
        trigger_type="replay",
        input_text=source.input_text,
        status="queued",
        version=1,
        fencing_token=0,
        strategy=source.strategy,
        extra_metadata={**(source.extra_metadata or {}), "replayed_from": source.id},
    )
    db.add(replay_row)
    await db.flush()
    db.add(JobQueueRecord(
        organization_id=org.id,
        execution_id=replay_row.id,
        job_type="workflow" if source.workflow_id else "execute",
        priority=8,
        payload={"replayed_from": source.id},
    ))
    await record_execution_event_with_outbox(
        db,
        organization_id=org.id,
        execution_id=replay_row.id,
        event_type="execution.queued",
        message=f"Replayed from execution {source.id[:8]}",
        payload={"replayed_from": source.id, "requested_by": user.id},
    )
    await db.commit()
    await event_hub.publish_stream_job(replay_row.id, org.id, {"replay_of": source.id})
    await db.refresh(replay_row)
    return _execution_dict(replay_row)


@router.post("/{execution_id}/approve")
async def approve_execution_step(
    execution_id: str,
    payload: ExecutionApproveIn,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("developer")),
    db: AsyncSession = Depends(get_db),
):
    user, org, _ = ctx
    row = await db.get(Execution, execution_id)
    if not row or row.organization_id != org.id:
        raise HTTPException(404, "Execution not found")
    if row.status != "waiting_approval":
        raise HTTPException(409, "Execution is not awaiting approval")

    if not payload.approved:
        row.status = "cancelled"
        row.version += 1
        row.error = f"Approval rejected on node '{payload.node_id}'"
        row.finished_at = datetime.now(timezone.utc)
        await record_execution_event_with_outbox(
            db,
            organization_id=org.id,
            execution_id=row.id,
            event_type="execution.approval_rejected",
            message=row.error,
            payload={"node_id": payload.node_id, "user_id": user.id},
        )
        await db.commit()
        return _execution_dict(row)

    approved_list = list(row.approved_nodes or [])
    if payload.node_id not in approved_list:
        approved_list.append(payload.node_id)
    row.approved_nodes = approved_list
    row.status = "queued"
    row.version += 1
    row.lease_expires_at = None
    db.add(JobQueueRecord(
        organization_id=org.id,
        execution_id=row.id,
        job_type="resume_approved",
        priority=10,
        payload={"approved_node": payload.node_id},
    ))
    await record_execution_event_with_outbox(
        db,
        organization_id=org.id,
        execution_id=row.id,
        event_type="execution.approved",
        message=f"Human approval granted for '{payload.node_id}'",
        payload={"node_id": payload.node_id, "approved_by": user.id},
    )
    await db.commit()
    await event_hub.publish_stream_job(row.id, org.id, {"approved": payload.node_id})
    return _execution_dict(row)
