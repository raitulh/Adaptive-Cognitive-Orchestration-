from __future__ import annotations

import secrets
from datetime import datetime, timezone

from aco.security.ssrf import validate_outbound_url
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from aco_api.db import get_db
from aco_api.dependencies import require_org_context
from aco_api.models import (
    AgentRecord,
    AuditLog,
    DeadLetterJob,
    Execution,
    JobQueueRecord,
    Notification,
    OrchestratorRecord,
    Organization,
    OrganizationMember,
    Project,
    User,
    WebhookRecord,
    WorkerInstance,
    WorkflowRecord,
)
from aco_api.schemas import WebhookCreate
from aco_api.security import encrypt_secret
from aco_api.services.audit import record_audit_log

router = APIRouter(tags=["operations"])


@router.get("/health")
async def health():
    return {"status": "ok", "service": "aco-api", "version": "0.2.0"}


@router.get("/ready")
async def ready(db: AsyncSession = Depends(get_db)):
    await db.execute(select(1))
    return {"status": "ready", "database": "connected"}


@router.get("/metrics")
async def metrics(db: AsyncSession = Depends(get_db)):
    queued = await db.scalar(select(func.count()).select_from(Execution).where(Execution.status == "queued")) or 0
    running = await db.scalar(select(func.count()).select_from(Execution).where(Execution.status == "running")) or 0
    completed = await db.scalar(select(func.count()).select_from(Execution).where(Execution.status == "completed")) or 0
    failed = await db.scalar(select(func.count()).select_from(Execution).where(Execution.status == "failed")) or 0
    workers = await db.scalar(select(func.count()).select_from(WorkerInstance).where(WorkerInstance.status == "online")) or 0
    lines = [
        "# HELP aco_executions_total Total executions by status",
        "# TYPE aco_executions_total gauge",
        f'aco_executions_total{{status="queued"}} {queued}',
        f'aco_executions_total{{status="running"}} {running}',
        f'aco_executions_total{{status="completed"}} {completed}',
        f'aco_executions_total{{status="failed"}} {failed}',
        "# HELP aco_workers_online Active worker instances",
        "# TYPE aco_workers_online gauge",
        f"aco_workers_online {workers}",
    ]
    return Response(content="\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")


@router.get("/api/v1/search")
async def global_search(
    q: str = "",
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    term = q.strip().lower()
    if not term:
        return {"projects": [], "agents": [], "orchestrators": [], "workflows": [], "executions": []}
    projects = (await db.scalars(select(Project).where(Project.organization_id == org.id))).all()
    agents = (await db.scalars(select(AgentRecord).where(AgentRecord.organization_id == org.id))).all()
    orchs = (await db.scalars(select(OrchestratorRecord).where(OrchestratorRecord.organization_id == org.id))).all()
    workflows = (await db.scalars(select(WorkflowRecord).where(WorkflowRecord.organization_id == org.id))).all()
    executions = (await db.scalars(select(Execution).where(Execution.organization_id == org.id).order_by(Execution.created_at.desc()).limit(100))).all()

    return {
        "projects": [{"id": p.id, "name": p.name} for p in projects if term in p.name.lower()][:5],
        "agents": [{"id": a.id, "name": a.name, "role": a.role} for a in agents if term in a.name.lower() or term in a.role.lower()][:5],
        "orchestrators": [{"id": o.id, "name": o.name, "strategy": o.strategy} for o in orchs if term in o.name.lower()][:5],
        "workflows": [{"id": w.id, "name": w.name} for w in workflows if term in w.name.lower()][:5],
        "executions": [{"id": e.id, "input": e.input_text[:80], "status": e.status} for e in executions if term in e.input_text.lower() or term in e.id.lower()][:5],
    }


@router.get("/api/v1/notifications")
async def list_notifications(
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    user, org, _ = ctx
    rows = (await db.scalars(
        select(Notification)
        .where(Notification.organization_id == org.id, (Notification.user_id == user.id) | (Notification.user_id.is_(None)))
        .order_by(Notification.created_at.desc())
        .limit(30)
    )).all()
    return [
        {"id": n.id, "title": n.title, "body": n.body, "severity": n.severity, "read": n.read_at is not None, "created_at": n.created_at}
        for n in rows
    ]


@router.post("/api/v1/notifications/{notification_id}/read")
async def mark_notification_read(
    notification_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    row = await db.get(Notification, notification_id)
    if not row or row.organization_id != org.id:
        raise HTTPException(404, "Notification not found")
    row.read_at = datetime.now(timezone.utc)
    await db.commit()
    return {"id": row.id, "read": True}


@router.get("/api/v1/audit-logs")
async def list_audit_logs(
    limit: int = 50,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("admin")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    rows = (await db.scalars(
        select(AuditLog).where(AuditLog.organization_id == org.id).order_by(AuditLog.created_at.desc()).limit(max(1, min(limit, 200)))
    )).all()
    return [
        {
            "id": a.id,
            "actor_user_id": a.actor_user_id,
            "action": a.action,
            "resource_type": a.resource_type,
            "resource_id": a.resource_id,
            "ip_address": a.ip_address,
            "metadata": a.extra_metadata,
            "created_at": a.created_at,
        }
        for a in rows
    ]


@router.get("/api/v1/webhooks")
async def list_webhooks(
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("admin")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    rows = (await db.scalars(select(WebhookRecord).where(WebhookRecord.organization_id == org.id))).all()
    return [
        {"id": w.id, "url": w.url, "events": w.events, "is_active": w.is_active, "created_at": w.created_at}
        for w in rows
    ]


@router.post("/api/v1/webhooks", status_code=201)
async def create_webhook(
    payload: WebhookCreate,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("admin")),
    db: AsyncSession = Depends(get_db),
):
    user, org, _ = ctx
    try:
        validate_outbound_url(payload.url)
    except Exception as exc:
        raise HTTPException(422, f"Webhook URL rejected: {exc}") from exc
    raw_secret = "whsec_" + secrets.token_urlsafe(24)
    row = WebhookRecord(
        organization_id=org.id,
        project_id=payload.project_id,
        url=payload.url,
        events=payload.events,
        secret_ciphertext=encrypt_secret(raw_secret),
    )
    db.add(row)
    await record_audit_log(
        db, organization_id=org.id, actor_user_id=user.id,
        action="webhook.created", resource_type="webhook", resource_id=row.id,
    )
    await db.commit()
    return {"id": row.id, "url": row.url, "events": row.events, "signing_secret": raw_secret, "warning": "Copy this signing secret now."}


@router.delete("/api/v1/webhooks/{webhook_id}", status_code=204)
async def delete_webhook(
    webhook_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("admin")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    row = await db.get(WebhookRecord, webhook_id)
    if not row or row.organization_id != org.id:
        raise HTTPException(404, "Webhook not found")
    await db.delete(row)
    await db.commit()
    return Response(status_code=204)


@router.get("/api/v1/workers")
async def list_workers(
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    del ctx
    rows = (await db.scalars(select(WorkerInstance).order_by(WorkerInstance.last_heartbeat_at.desc()))).all()
    return [
        {
            "id": w.id,
            "hostname": w.hostname,
            "status": w.status,
            "active_executions": w.active_executions,
            "last_heartbeat_at": w.last_heartbeat_at,
            "started_at": w.started_at,
        }
        for w in rows
    ]


@router.get("/api/v1/dead-letter-jobs")
async def list_dead_letter_jobs(
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("admin")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    rows = (await db.scalars(
        select(DeadLetterJob).where(DeadLetterJob.organization_id == org.id).order_by(DeadLetterJob.created_at.desc()).limit(50)
    )).all()
    return [
        {"id": d.id, "execution_id": d.execution_id, "reason": d.reason, "category": d.category, "replayed_at": d.replayed_at, "created_at": d.created_at}
        for d in rows
    ]


@router.post("/api/v1/dead-letter-jobs/{dlq_id}/replay")
async def replay_dead_letter_job(
    dlq_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("admin")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    dlq = await db.get(DeadLetterJob, dlq_id)
    if not dlq or dlq.organization_id != org.id:
        raise HTTPException(404, "Dead-letter job not found")
    ex = await db.get(Execution, dlq.execution_id)
    if not ex or ex.organization_id != org.id:
        raise HTTPException(404, "Execution not found")
    ex.status = "queued"
    ex.attempt_count = 0
    ex.error = None
    ex.finished_at = None
    ex.lease_expires_at = None
    dlq.replayed_at = datetime.now(timezone.utc)
    db.add(JobQueueRecord(organization_id=org.id, execution_id=ex.id, job_type="dlq_replay", priority=8, payload={"dlq_id": dlq.id}))
    await db.commit()
    return {"message": "Requeued from dead-letter queue", "execution_id": ex.id}
