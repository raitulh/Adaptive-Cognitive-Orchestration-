from __future__ import annotations

from datetime import datetime, timezone

from aco.evaluation.benchmarks import BenchmarkCase, BenchmarkSuite
from aco.learning.bandit import LearningEvaluator
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aco_api.db import get_db
from aco_api.dependencies import get_project_in_org, require_org_context
from aco_api.models import (
    BenchmarkReport,
    EvaluationDataset,
    EvaluationRun,
    ExecutionFeedback,
    LearningExperiment,
    LearningPolicy,
    LearningPolicyVersion,
    Organization,
    OrganizationMember,
    StrategyEvaluation,
    StrategyRegistryRecord,
    User,
)
from aco_api.schemas import EvaluationRunIn
from aco_api.services.audit import record_audit_log

router = APIRouter(prefix="/api/v1", tags=["evaluations"])


class BenchmarkRunIn(BaseModel):
    project_id: str
    name: str = "RQ1-RQ6 Benchmark Suite"
    strategies: list[str] = Field(
        default_factory=lambda: ["sequential", "parallel", "supervisor", "reviewer_loop", "adaptive"]
    )
    repetitions: int = Field(default=1, ge=1, le=10)
    seed: int = 42


@router.get("/evaluations")
async def list_experiments(
    project_id: str | None = None,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    stmt = select(LearningExperiment).where(LearningExperiment.organization_id == org.id)
    if project_id:
        await get_project_in_org(db, org, project_id)
        stmt = stmt.where(LearningExperiment.project_id == project_id)
    exps = (await db.scalars(stmt.order_by(LearningExperiment.created_at.desc()).limit(30))).all()
    exp_ids = [e.id for e in exps]
    eval_rows = (await db.scalars(
        select(StrategyEvaluation).where(StrategyEvaluation.experiment_id.in_(exp_ids))
    )).all() if exp_ids else []
    by_exp: dict[str, list[dict]] = {}
    for ev in eval_rows:
        by_exp.setdefault(ev.experiment_id, []).append({
            "strategy_name": ev.strategy_name,
            "success_rate": ev.success_rate,
            "avg_latency_ms": ev.avg_latency_ms,
            "avg_tokens": ev.avg_tokens,
            "quality_score": ev.quality_score,
            "sample_size": ev.sample_size,
        })
    return [
        {
            "id": e.id,
            "project_id": e.project_id,
            "name": e.name,
            "status": e.status,
            "baseline_strategy": e.baseline_strategy,
            "candidate_strategy": e.candidate_strategy,
            "summary": e.summary,
            "results": by_exp.get(e.id, []),
            "created_at": e.created_at,
        }
        for e in exps
    ]


@router.post("/evaluations/run", status_code=201)
async def run_evaluation_experiment(
    payload: EvaluationRunIn,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("developer")),
    db: AsyncSession = Depends(get_db),
):
    user, org, _ = ctx
    await get_project_in_org(db, org, payload.project_id)
    dataset = EvaluationDataset(
        organization_id=org.id,
        project_id=payload.project_id,
        name=f"{payload.name} dataset",
        cases=payload.cases,
    )
    db.add(dataset)
    await db.flush()

    bench_cases = [
        BenchmarkCase(
            id=str(c.get("id", f"case-{idx+1}")),
            category=str(c.get("category", "custom")),
            task=str(c.get("task", "Summarize the task")),
            required_substrings=list(c.get("required_substrings", [])),
            agent_count=int(c.get("agent_count", 2)),
        )
        for idx, c in enumerate(payload.cases)
    ]
    report = await BenchmarkSuite(cases=bench_cases).run(
        strategies=(payload.baseline_strategy, payload.candidate_strategy),
        repetitions=1,
    )
    exp = LearningExperiment(
        organization_id=org.id,
        project_id=payload.project_id,
        dataset_id=dataset.id,
        name=payload.name,
        status="completed",
        baseline_strategy=payload.baseline_strategy,
        candidate_strategy=payload.candidate_strategy,
        summary=report,
        created_by=user.id,
    )
    db.add(exp)
    await db.flush()
    for s in report["strategies"]:
        db.add(StrategyEvaluation(
            organization_id=org.id,
            experiment_id=exp.id,
            strategy_name=s["strategy"],
            success_rate=s["success_rate"],
            avg_latency_ms=s["mean_latency_ms"],
            avg_tokens=s["mean_tokens"],
            quality_score=s["mean_quality"],
            sample_size=s["runs"],
        ))
    db.add(EvaluationRun(
        organization_id=org.id,
        project_id=payload.project_id,
        dataset_id=dataset.id,
        experiment_id=exp.id,
        status="completed",
        selector_type="contextual_bandit",
        metrics=report.get("research_questions", {}),
        completed_at=datetime.now(timezone.utc),
    ))
    await db.commit()
    return {"id": exp.id, "name": exp.name, "report": report}


@router.get("/benchmarks")
async def list_benchmark_reports(
    project_id: str | None = None,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    stmt = select(BenchmarkReport).where(BenchmarkReport.organization_id == org.id)
    if project_id:
        await get_project_in_org(db, org, project_id)
        stmt = stmt.where(BenchmarkReport.project_id == project_id)
    rows = (await db.scalars(stmt.order_by(BenchmarkReport.created_at.desc()).limit(20))).all()
    return [
        {
            "id": r.id,
            "project_id": r.project_id,
            "name": r.name,
            "seed": r.seed,
            "summary": r.summary,
            "research_questions": r.research_questions,
            "created_at": r.created_at,
        }
        for r in rows
    ]


@router.post("/benchmarks/run", status_code=201)
async def run_benchmark_suite(
    payload: BenchmarkRunIn,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("developer")),
    db: AsyncSession = Depends(get_db),
):
    user, org, _ = ctx
    await get_project_in_org(db, org, payload.project_id)
    report = await BenchmarkSuite(seed=payload.seed).run(
        strategies=tuple(payload.strategies),
        repetitions=payload.repetitions,
    )
    row = BenchmarkReport(
        organization_id=org.id,
        project_id=payload.project_id,
        name=payload.name,
        seed=payload.seed,
        summary={"strategies": report.get("strategies", []), "environment": report.get("environment", {})},
        research_questions=report.get("research_questions", {}),
        created_by=user.id,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return {"id": row.id, "name": row.name, "report": report, "created_at": row.created_at}


@router.get("/strategies")
async def list_strategy_policies(
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    rows = (await db.scalars(
        select(StrategyRegistryRecord).where(StrategyRegistryRecord.organization_id == org.id).order_by(StrategyRegistryRecord.version.desc())
    )).all()
    if not rows:
        bootstrap = StrategyRegistryRecord(
            organization_id=org.id,
            name="contextual-bandit",
            version=1,
            status="active",
            weights={"sequential": [0.0] * 6, "parallel": [0.0] * 6},
            metrics={"mean_reward": 0.0, "samples": 0},
        )
        db.add(bootstrap)
        await db.commit()
        await db.refresh(bootstrap)
        rows = [bootstrap]
    return [
        {
            "id": r.id,
            "name": r.name,
            "version": r.version,
            "status": r.status,
            "metrics": r.metrics,
            "approved_by": r.approved_by,
            "approved_at": r.approved_at,
            "created_at": r.created_at,
        }
        for r in rows
    ]


@router.post("/strategies/{policy_id}/promote")
async def promote_strategy_policy(
    policy_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("admin")),
    db: AsyncSession = Depends(get_db),
):
    user, org, _ = ctx
    target = await db.get(StrategyRegistryRecord, policy_id)
    if not target or target.organization_id != org.id:
        raise HTTPException(404, "Strategy policy not found")
    actives = (await db.scalars(
        select(StrategyRegistryRecord).where(
            StrategyRegistryRecord.organization_id == org.id,
            StrategyRegistryRecord.status == "active",
        )
    )).all()
    for a in actives:
        a.status = "rolled_back"
    target.status = "active"
    target.approved_by = user.id
    target.approved_at = datetime.now(timezone.utc)
    await record_audit_log(
        db, organization_id=org.id, actor_user_id=user.id,
        action="strategy.promoted", resource_type="strategy_registry", resource_id=target.id,
    )
    await db.commit()
    return {"id": target.id, "status": target.status, "approved_by": target.approved_by}


@router.post("/strategies/{policy_id}/rollback")
async def rollback_strategy_policy(
    policy_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("admin")),
    db: AsyncSession = Depends(get_db),
):
    user, org, _ = ctx
    target = await db.get(StrategyRegistryRecord, policy_id)
    if not target or target.organization_id != org.id:
        raise HTTPException(404, "Target rollback policy not found")
    actives = (await db.scalars(
        select(StrategyRegistryRecord).where(
            StrategyRegistryRecord.organization_id == org.id,
            StrategyRegistryRecord.status == "active",
        )
    )).all()
    for a in actives:
        if a.id != target.id:
            a.status = "rolled_back"
    target.status = "active"
    target.approved_by = user.id
    target.approved_at = datetime.now(timezone.utc)
    await record_audit_log(
        db, organization_id=org.id, actor_user_id=user.id,
        action="strategy.rolled_back", resource_type="strategy_registry", resource_id=target.id,
    )
    await db.commit()
    return {"id": target.id, "version": target.version, "status": target.status, "approved_by": target.approved_by}


@router.get("/learning/report")
async def get_learning_report(
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    feedbacks = (await db.scalars(
        select(ExecutionFeedback)
        .where(ExecutionFeedback.organization_id == org.id)
        .order_by(ExecutionFeedback.created_at.asc())
        .limit(500)
    )).all()
    policies = (await db.scalars(
        select(LearningPolicy).where(LearningPolicy.organization_id == org.id)
    )).all()
    policy_versions = (await db.scalars(
        select(LearningPolicyVersion)
        .where(LearningPolicyVersion.organization_id == org.id)
        .order_by(LearningPolicyVersion.version.desc())
        .limit(30)
    )).all()

    by_strategy: dict[str, list[ExecutionFeedback]] = {}
    for fb in feedbacks:
        by_strategy.setdefault(fb.strategy, []).append(fb)

    strategy_stats = [
        {
            "strategy": strat,
            "samples": len(rows),
            "mean_reward": round(sum(r.reward for r in rows) / len(rows), 4),
            "success_rate": round(sum(1 for r in rows if r.success) / len(rows), 4),
            "mean_latency_ms": round(sum(r.latency_ms for r in rows) / len(rows), 2),
        }
        for strat, rows in sorted(by_strategy.items())
    ]

    learning_summary: dict = {}
    if feedbacks:
        rewards = [max(0.0, min(1.0, float(r.reward))) for r in feedbacks]
        strats = [r.strategy for r in feedbacks]
        best_stat = max(strategy_stats, key=lambda item: item["mean_reward"]) if strategy_stats else None
        best_strat = best_stat["strategy"] if best_stat else strats[0]
        best_mean = float(best_stat["mean_reward"]) if best_stat else rewards[0]
        learning_summary = LearningEvaluator.evaluate(
            chosen_rewards=rewards,
            oracle_rewards=[max(r, best_mean) for r in rewards],
            chosen_strategies=strats,
            oracle_strategies=[best_strat for _ in strats],
        )

    return {
        "feedback_count": len(feedbacks),
        "strategy_stats": strategy_stats,
        "learning_metrics": learning_summary,
        "policies": [{"id": p.id, "name": p.name, "selector_type": p.selector_type, "active_version": p.active_version} for p in policies],
        "policy_versions": [
            {"id": pv.id, "version": pv.version, "status": pv.status, "metrics": pv.metrics, "created_at": pv.created_at}
            for pv in policy_versions
        ],
    }
