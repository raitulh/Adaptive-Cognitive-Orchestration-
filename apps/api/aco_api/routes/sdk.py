from __future__ import annotations

from datetime import datetime, timezone

from aco.learning.bandit import LearningEvaluator, StrategyRegistry
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aco_api.db import get_db
from aco_api.dependencies import apply_rls_context
from aco_api.models import (
    ApiKey,
    Execution,
    ExecutionEventRecord,
    ExecutionFeedback,
    JobQueueRecord,
    OrchestratorRecord,
    OrganizationMember,
    Project,
    WorkflowRecord,
)
from aco_api.routes.executions import _event_dict, _execution_dict
from aco_api.schemas import SDKExecutionCreate
from aco_api.security import _aware, token_hash
from aco_api.services.events_bus import event_hub, record_execution_event_with_outbox
from aco_api.services.pg_memory import PgMemoryStore

router = APIRouter(prefix="/api/v1/sdk", tags=["sdk"])


async def authenticate_project_api_key(
    request: Request,
    db: AsyncSession,
    required_scope: str,
) -> tuple[ApiKey, Project]:
    authorization = request.headers.get("authorization", "")
    scheme, _, raw = authorization.partition(" ")
    if scheme.lower() != "bearer" or not raw.startswith("aco_live_"):
        raise HTTPException(401, "A project API key is required")
    key = await db.scalar(select(ApiKey).where(ApiKey.key_hash == token_hash(raw)))
    now = datetime.now(timezone.utc)
    if not key or key.revoked_at or (key.expires_at and _aware(key.expires_at) <= now):
        raise HTTPException(401, "API key is invalid, expired, or revoked")
    if required_scope not in (key.scopes or []):
        raise HTTPException(403, f"API key lacks required scope: {required_scope}")
    project = await db.get(Project, key.project_id)
    if not project:
        raise HTTPException(404, "API key project no longer exists")
    await apply_rls_context(db, project.organization_id)
    key.last_used_at = now
    await db.flush()
    return key, project


@router.post("/executions", status_code=202)
async def sdk_create_execution(
    payload: SDKExecutionCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    key, project = await authenticate_project_api_key(request, db, "executions:write")
    if not payload.orchestrator_id and not payload.workflow_id:
        raise HTTPException(422, "Provide orchestrator_id or workflow_id")

    workflow_row: WorkflowRecord | None = None
    if payload.orchestrator_id:
        orch = await db.scalar(select(OrchestratorRecord).where(
            OrchestratorRecord.id == payload.orchestrator_id,
            OrchestratorRecord.project_id == project.id,
        ))
        if not orch:
            raise HTTPException(404, "Orchestrator not found in the API key project")
    if payload.workflow_id:
        workflow_row = await db.scalar(select(WorkflowRecord).where(
            WorkflowRecord.id == payload.workflow_id,
            WorkflowRecord.project_id == project.id,
        ))
        if not workflow_row:
            raise HTTPException(404, "Workflow not found in the API key project")

    owner = await db.scalar(select(OrganizationMember.user_id).where(
        OrganizationMember.organization_id == project.organization_id
    ).limit(1))
    if not owner:
        raise HTTPException(403, "Project has no active organization owner")

    idempotency_key = request.headers.get("Idempotency-Key")
    if idempotency_key:
        if len(idempotency_key) > 120:
            raise HTTPException(422, "Idempotency-Key must be at most 120 characters")
        existing = await db.scalar(select(Execution).where(
            Execution.project_id == project.id,
            Execution.idempotency_key == idempotency_key,
        ))
        if existing:
            if existing.input_text != payload.input or existing.orchestrator_id != payload.orchestrator_id:
                raise HTTPException(409, "Idempotency key was already used with a different request")
            return _execution_dict(existing)

    execution = Execution(
        organization_id=project.organization_id,
        project_id=project.id,
        orchestrator_id=payload.orchestrator_id,
        workflow_id=payload.workflow_id,
        workflow_version=workflow_row.version if workflow_row else None,
        requested_by=owner,
        trigger_type="sdk",
        input_text=payload.input,
        idempotency_key=idempotency_key,
        status="queued",
        version=1,
        fencing_token=0,
        strategy="workflow" if workflow_row else None,
        extra_metadata={"workflow_snapshot": workflow_row.definition} if workflow_row else {},
    )
    db.add(execution)
    await db.flush()
    db.add(JobQueueRecord(
        organization_id=project.organization_id,
        execution_id=execution.id,
        job_type="workflow" if workflow_row else "execute",
        priority=5,
        payload={"api_key_id": key.id},
    ))
    await record_execution_event_with_outbox(
        db,
        organization_id=project.organization_id,
        execution_id=execution.id,
        event_type="execution.queued",
        message="Execution queued through SDK API",
        payload={"api_key_id": key.id},
    )
    await db.commit()
    await event_hub.publish_stream_job(execution.id, project.organization_id, {"sdk": True})
    await db.refresh(execution)
    return _execution_dict(execution)


@router.get("/executions")
async def sdk_list_executions(
    request: Request,
    limit: int = 50,
    offset: int = 0,
    db: AsyncSession = Depends(get_db),
):
    _, project = await authenticate_project_api_key(request, db, "executions:read")
    rows = (await db.scalars(
        select(Execution)
        .where(Execution.project_id == project.id)
        .order_by(Execution.created_at.desc())
        .limit(max(1, min(limit, 100)))
        .offset(max(0, offset))
    )).all()
    await db.commit()
    return [_execution_dict(row) for row in rows]


@router.get("/executions/{execution_id}")
async def sdk_get_execution(execution_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    _, project = await authenticate_project_api_key(request, db, "executions:read")
    row = await db.get(Execution, execution_id)
    if not row or row.project_id != project.id:
        raise HTTPException(404, "Execution not found")
    await db.commit()
    return _execution_dict(row)


@router.get("/executions/{execution_id}/events")
async def sdk_get_execution_events(execution_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    _, project = await authenticate_project_api_key(request, db, "executions:read")
    row = await db.get(Execution, execution_id)
    if not row or row.project_id != project.id:
        raise HTTPException(404, "Execution not found")
    events = (await db.scalars(
        select(ExecutionEventRecord)
        .where(ExecutionEventRecord.execution_id == execution_id)
        .order_by(ExecutionEventRecord.created_at.asc())
    )).all()
    await db.commit()
    return [_event_dict(ev) for ev in events]


@router.post("/executions/{execution_id}/cancel")
async def sdk_cancel_execution(execution_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    _, project = await authenticate_project_api_key(request, db, "executions:write")
    row = await db.get(Execution, execution_id)
    if not row or row.project_id != project.id:
        raise HTTPException(404, "Execution not found")
    if row.status in {"completed", "failed", "cancelled", "timed_out"}:
        raise HTTPException(409, "Execution is already terminal")
    row.status = "cancelled"
    row.version += 1
    row.finished_at = datetime.now(timezone.utc)
    await record_execution_event_with_outbox(
        db,
        organization_id=project.organization_id,
        execution_id=row.id,
        event_type="execution.cancelled",
        message="Execution cancelled through SDK API",
        payload={},
    )
    await db.commit()
    return _execution_dict(row)


@router.post("/executions/{execution_id}/replay", status_code=202)
async def sdk_replay_execution(execution_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    key, project = await authenticate_project_api_key(request, db, "executions:write")
    source = await db.get(Execution, execution_id)
    if not source or source.project_id != project.id:
        raise HTTPException(404, "Execution not found")
    replay_row = Execution(
        organization_id=project.organization_id,
        project_id=project.id,
        orchestrator_id=source.orchestrator_id,
        workflow_id=source.workflow_id,
        workflow_version=source.workflow_version,
        requested_by=source.requested_by,
        trigger_type="sdk_replay",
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
        organization_id=project.organization_id,
        execution_id=replay_row.id,
        job_type="workflow" if source.workflow_id else "execute",
        priority=8,
        payload={"api_key_id": key.id, "replayed_from": source.id},
    ))
    await record_execution_event_with_outbox(
        db,
        organization_id=project.organization_id,
        execution_id=replay_row.id,
        event_type="execution.queued",
        message=f"SDK replayed execution {source.id[:8]}",
        payload={"replayed_from": source.id},
    )
    await db.commit()
    await event_hub.publish_stream_job(replay_row.id, project.organization_id, {"replay_of": source.id})
    await db.refresh(replay_row)
    return _execution_dict(replay_row)


@router.get("/memory")
async def sdk_inspect_memory(
    request: Request,
    q: str = "",
    limit: int = 20,
    db: AsyncSession = Depends(get_db),
):
    _, project = await authenticate_project_api_key(request, db, "executions:read")
    store = PgMemoryStore(db, project_id=project.id)
    hits = await store.search_with_scores(
        scope=project.name,
        query=q,
        tenant_id=project.organization_id,
        limit=max(1, min(limit, 50)),
    )
    await db.commit()
    return [
        {
            "id": item.id,
            "scope": item.scope,
            "kind": item.kind,
            "content": item.content,
            "importance": item.importance,
            "version": item.version,
            "rrf_score": score,
            "created_at": item.created_at,
        }
        for item, score in hits
    ]


@router.get("/strategies")
async def sdk_list_strategies(request: Request, db: AsyncSession = Depends(get_db)):
    await authenticate_project_api_key(request, db, "executions:read")
    await db.commit()
    return [
        {
            "name": s.name,
            "description": s.description,
            "min_agents": s.min_agents,
            "supports_parallel": s.supports_parallel,
            "version": s.version,
        }
        for s in StrategyRegistry().list()
    ]


@router.get("/learning/report")
async def sdk_learning_report(request: Request, db: AsyncSession = Depends(get_db)):
    _, project = await authenticate_project_api_key(request, db, "executions:read")
    feedbacks = (await db.scalars(
        select(ExecutionFeedback)
        .where(ExecutionFeedback.organization_id == project.organization_id)
        .order_by(ExecutionFeedback.created_at.asc())
        .limit(500)
    )).all()
    metrics = {}
    if feedbacks:
        rewards = [max(0.0, min(1.0, float(r.reward))) for r in feedbacks]
        strats = [r.strategy for r in feedbacks]
        by_s: dict[str, list[float]] = {}
        for r in feedbacks:
            by_s.setdefault(r.strategy, []).append(max(0.0, min(1.0, float(r.reward))))
        best_strat = max(by_s, key=lambda s: sum(by_s[s]) / len(by_s[s]))
        best_mean = round(sum(by_s[best_strat]) / len(by_s[best_strat]), 4)
        metrics = LearningEvaluator.evaluate(
            chosen_rewards=rewards,
            oracle_rewards=[max(r, best_mean) for r in rewards],
            chosen_strategies=strats,
            oracle_strategies=[best_strat for _ in strats],
        )
    await db.commit()
    return {"feedback_count": len(feedbacks), "learning_metrics": metrics}
