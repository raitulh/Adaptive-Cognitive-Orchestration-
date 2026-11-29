from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from aco_api.db import get_db
from aco_api.dependencies import get_project_in_org, require_org_context
from aco_api.models import (
    AgentRecord,
    Execution,
    ExecutionFeedback,
    ExecutionStep,
    OrchestratorRecord,
    Organization,
    OrganizationMember,
    Project,
    UsageRecord,
    User,
)

router = APIRouter(prefix="/api/v1", tags=["analytics"])


async def _scoped_project_ids(db: AsyncSession, org: Organization, project_id: str | None) -> list[str]:
    if project_id:
        await get_project_in_org(db, org, project_id)
        return [project_id]
    rows = (await db.scalars(select(Project.id).where(Project.organization_id == org.id))).all()
    return list(rows)


@router.get("/dashboard/overview")
async def dashboard_overview(
    project_id: str | None = None,
    days: int = 30,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    ids = await _scoped_project_ids(db, org, project_id)
    if not ids:
        return {
            "projects": 0, "agents": 0, "orchestrators": 0, "executions": 0,
            "completed": 0, "failed": 0, "queued": 0, "running": 0, "waiting_approval": 0,
            "avg_duration_ms": 0.0, "total_tokens": 0, "estimated_cost_usd": 0.0,
            "recent_executions": [], "trend": [],
        }

    cutoff = datetime.now(timezone.utc) - timedelta(days=max(1, min(days, 365)))
    agent_count = await db.scalar(select(func.count()).select_from(AgentRecord).where(AgentRecord.project_id.in_(ids))) or 0
    orch_count = await db.scalar(select(func.count()).select_from(OrchestratorRecord).where(OrchestratorRecord.project_id.in_(ids))) or 0
    exec_rows = (await db.scalars(
        select(Execution).where(Execution.project_id.in_(ids), Execution.created_at >= cutoff).order_by(Execution.created_at.desc())
    )).all()

    counts: dict[str, int] = defaultdict(int)
    durations: list[float] = []
    by_day: dict[str, dict[str, int]] = defaultdict(lambda: {"completed": 0, "failed": 0, "total": 0})
    total_tokens = 0
    total_cost = 0.0

    for row in exec_rows:
        counts[row.status] += 1
        if row.duration_ms is not None:
            durations.append(float(row.duration_ms))
        total_tokens += int(row.total_tokens or 0)
        total_cost += float(row.estimated_cost_usd or 0.0)
        day_key = row.created_at.strftime("%Y-%m-%d")
        by_day[day_key]["total"] += 1
        if row.status == "completed":
            by_day[day_key]["completed"] += 1
        elif row.status == "failed":
            by_day[day_key]["failed"] += 1

    trend = [{"date": k, **v} for k, v in sorted(by_day.items())]
    return {
        "projects": len(ids),
        "agents": int(agent_count),
        "orchestrators": int(orch_count),
        "executions": len(exec_rows),
        "completed": counts["completed"],
        "failed": counts["failed"],
        "queued": counts["queued"],
        "running": counts["running"],
        "waiting_approval": counts["waiting_approval"],
        "avg_duration_ms": round(sum(durations) / len(durations), 2) if durations else 0.0,
        "total_tokens": total_tokens,
        "estimated_cost_usd": round(total_cost, 6),
        "recent_executions": [
            {
                "id": r.id,
                "project_id": r.project_id,
                "orchestrator_id": r.orchestrator_id,
                "input": r.input_text,
                "status": r.status,
                "strategy": r.strategy,
                "output": r.output_text,
                "error": r.error,
                "duration_ms": r.duration_ms,
                "created_at": r.created_at,
            }
            for r in exec_rows[:8]
        ],
        "trend": trend,
    }


@router.get("/analytics/overview")
async def analytics_overview(
    project_id: str | None = None,
    days: int = 30,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    return await dashboard_overview(project_id=project_id, days=days, ctx=ctx, db=db)


@router.get("/analytics/executions")
async def analytics_executions(
    project_id: str | None = None,
    days: int = 30,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    ids = await _scoped_project_ids(db, org, project_id)
    if not ids:
        return {"by_status": [], "by_day": [], "latency_samples_ms": []}
    cutoff = datetime.now(timezone.utc) - timedelta(days=max(1, min(days, 365)))
    rows = (await db.scalars(
        select(Execution).where(Execution.project_id.in_(ids), Execution.created_at >= cutoff).order_by(Execution.created_at.asc())
    )).all()
    status_counts: dict[str, int] = defaultdict(int)
    day_stats: dict[str, dict[str, float]] = defaultdict(lambda: {"total": 0, "completed": 0, "failed": 0, "avg_duration_ms": 0.0, "_dur_sum": 0.0, "_dur_n": 0})
    for r in rows:
        status_counts[r.status] += 1
        day = r.created_at.strftime("%Y-%m-%d")
        day_stats[day]["total"] += 1
        if r.status == "completed":
            day_stats[day]["completed"] += 1
        elif r.status == "failed":
            day_stats[day]["failed"] += 1
        if r.duration_ms is not None:
            day_stats[day]["_dur_sum"] += float(r.duration_ms)
            day_stats[day]["_dur_n"] += 1
    by_day = []
    for day, d in sorted(day_stats.items()):
        avg_d = round(d["_dur_sum"] / d["_dur_n"], 2) if d["_dur_n"] else 0.0
        by_day.append({"date": day, "total": int(d["total"]), "completed": int(d["completed"]), "failed": int(d["failed"]), "avg_duration_ms": avg_d})
    return {
        "by_status": [{"status": k, "count": v} for k, v in sorted(status_counts.items())],
        "by_day": by_day,
        "latency_samples_ms": [round(float(r.duration_ms), 2) for r in rows if r.duration_ms is not None][-50:],
    }


@router.get("/analytics/agents")
async def analytics_agents(
    project_id: str | None = None,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    ids = await _scoped_project_ids(db, org, project_id)
    if not ids:
        return []
    steps = (await db.scalars(
        select(ExecutionStep).where(ExecutionStep.organization_id == org.id)
    )).all()
    by_actor: dict[str, dict] = defaultdict(lambda: {"actor": "", "calls": 0, "tokens": 0, "avg_latency_ms": 0.0, "_lat": 0.0})
    for s in steps:
        entry = by_actor[s.actor]
        entry["actor"] = s.actor
        entry["calls"] += 1
        entry["tokens"] += int(s.input_tokens or 0) + int(s.output_tokens or 0)
        entry["_lat"] += float(s.latency_ms or 0.0)
    out = []
    for d in by_actor.values():
        d["avg_latency_ms"] = round(d["_lat"] / max(1, d["calls"]), 2)
        del d["_lat"]
        out.append(d)
    return sorted(out, key=lambda x: x["calls"], reverse=True)


@router.get("/analytics/models")
async def analytics_models(
    project_id: str | None = None,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    ids = await _scoped_project_ids(db, org, project_id)
    if not ids:
        return []
    rows = (await db.scalars(select(UsageRecord).where(UsageRecord.project_id.in_(ids)))).all()
    agg: dict[tuple[str, str], dict] = {}
    for r in rows:
        k = (r.provider, r.model)
        if k not in agg:
            agg[k] = {"provider": r.provider, "model": r.model, "requests": 0, "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}
        agg[k]["requests"] += 1
        agg[k]["input_tokens"] += int(r.input_tokens or 0)
        agg[k]["output_tokens"] += int(r.output_tokens or 0)
        agg[k]["cost_usd"] = round(agg[k]["cost_usd"] + float(r.cost_usd or 0.0), 6)
    return list(agg.values())


@router.get("/analytics/strategies")
async def analytics_strategies(
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    rows = (await db.scalars(
        select(ExecutionFeedback).where(ExecutionFeedback.organization_id == org.id)
    )).all()
    agg: dict[str, dict] = {}
    for r in rows:
        item = agg.setdefault(r.strategy, {
            "strategy": r.strategy, "runs": 0, "successes": 0, "_reward": 0.0, "_lat": 0.0, "_tok": 0
        })
        item["runs"] += 1
        if r.success:
            item["successes"] += 1
        item["_reward"] += float(r.reward)
        item["_lat"] += float(r.latency_ms)
        item["_tok"] += int(r.tokens)
    result = []
    for item in agg.values():
        n = max(1, item["runs"])
        result.append({
            "strategy": item["strategy"],
            "runs": item["runs"],
            "success_rate": round(item["successes"] / n, 4),
            "avg_reward": round(item["_reward"] / n, 4),
            "avg_latency_ms": round(item["_lat"] / n, 2),
            "avg_tokens": round(item["_tok"] / n, 2),
        })
    return result
