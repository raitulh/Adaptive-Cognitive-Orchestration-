from __future__ import annotations

import asyncio
import json
import logging
import os
import socket
import time
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from aco import Engine, Orchestrator, Workflow
from aco.models import AgentResult, Checkpoint, ExecutionStatus, MemoryKind
from aco.observability import configure_otel_exporter
from aco.recovery import CheckpointStore
from aco_api.config import get_settings
from aco_api.db import SessionLocal
from aco_api.dependencies import apply_rls_context
from aco_api.models import (
    AgentRecord,
    CoordinationEvent,
    DeadLetterJob,
    DelegationRecord,
    Execution,
    ExecutionCheckpoint,
    ExecutionFeedback,
    ExecutionLease,
    ExecutionResultRecord,
    ExecutionStep,
    ExecutionTask,
    OrchestratorRecord,
    StrategyRegistryRecord,
    UsageRecord,
    WorkerInstance,
)
from aco_api.services.audit import create_notification, dispatch_webhooks
from aco_api.services.events_bus import event_hub, record_execution_event_with_outbox
from aco_api.services.pg_memory import PgMemoryStore
from aco_api.services.runtime_bridge import agent_from_record, build_provider_registry, build_tool_registry
from aco_api.services.storage import object_storage
from sqlalchemy import or_, select
from sqlalchemy.orm import selectinload

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("aco.worker")
settings = get_settings()
configure_otel_exporter(service_name="aco-worker", otlp_endpoint=settings.otel_exporter_otlp_endpoint)
WORKER_INSTANCE_ID = f"{settings.worker_id}-{os.getpid()}-{uuid4().hex[:6]}"


class DbCheckpointStore(CheckpointStore):
    """Durable checkpoint store that persists snapshots directly to PostgreSQL/SQLite and object storage."""

    def __init__(self, *, organization_id: str, execution_id: str) -> None:
        self.organization_id = organization_id
        self.execution_id = execution_id
        self._cache: dict[str, Checkpoint] = {}
        self._order: list[str] = []

    async def save(self, checkpoint: Checkpoint) -> None:
        self._cache[checkpoint.id] = checkpoint
        if checkpoint.id not in self._order:
            self._order.append(checkpoint.id)
        snap_dict = checkpoint.model_dump(mode="json")
        obj_key = await object_storage.put_text(
            f"checkpoints/{self.organization_id}/{self.execution_id}/{checkpoint.id}.json",
            json.dumps(snap_dict),
        )
        async with SessionLocal() as cp_db:
            await apply_rls_context(cp_db, self.organization_id)
            existing = await cp_db.get(ExecutionCheckpoint, checkpoint.id)
            if not existing:
                cp_db.add(ExecutionCheckpoint(
                    id=checkpoint.id,
                    organization_id=self.organization_id,
                    execution_id=self.execution_id,
                    schema_version=checkpoint.schema_version,
                    checkpoint_type=checkpoint.checkpoint_type,
                    step_index=checkpoint.step_index,
                    completed_nodes=checkpoint.completed_nodes,
                    skipped_nodes=checkpoint.skipped_nodes,
                    failed_nodes=checkpoint.failed_nodes,
                    pending_approval_node=checkpoint.pending_approval_node,
                    state_snapshot={"node_outputs": snap_dict.get("node_outputs", {})},
                    object_key=obj_key,
                    expires_at=checkpoint.expires_at,
                ))
                await cp_db.commit()

    def seed_cached(self, checkpoint: Checkpoint) -> None:
        self._cache[checkpoint.id] = checkpoint
        if checkpoint.id not in self._order:
            self._order.append(checkpoint.id)

    async def load(self, checkpoint_id: str) -> Checkpoint | None:
        cp = self._cache.get(checkpoint_id)
        if cp and cp.expires_at and _as_utc(cp.expires_at) <= datetime.now(timezone.utc):
            return None
        return cp

    async def latest(self, execution_id: str) -> Checkpoint | None:
        now = datetime.now(timezone.utc)
        for cid in reversed(self._order):
            cp = self._cache.get(cid)
            if cp and cp.execution_id == execution_id and (not cp.expires_at or _as_utc(cp.expires_at) > now):
                return cp
        return None

    async def list_for_execution(self, execution_id: str) -> list[Checkpoint]:
        return [self._cache[cid] for cid in self._order if self._cache[cid].execution_id == execution_id]


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


async def upsert_worker_heartbeat(*, active_executions: int = 0, status: str = "online") -> None:
    try:
        async with SessionLocal() as db:
            row = await db.get(WorkerInstance, WORKER_INSTANCE_ID)
            now = datetime.now(timezone.utc)
            if not row:
                row = WorkerInstance(
                    id=WORKER_INSTANCE_ID,
                    hostname=socket.gethostname(),
                    status=status,
                    active_executions=active_executions,
                    last_heartbeat_at=now,
                )
                db.add(row)
            else:
                row.status = status
                row.active_executions = active_executions
                row.last_heartbeat_at = now
            await db.commit()
    except Exception:
        logger.debug("Worker heartbeat skipped (DB unavailable)", exc_info=True)


async def claim_one() -> str | None:
    async with SessionLocal() as db:
        async with db.begin():
            now = datetime.now(timezone.utc)
            query = (
                select(Execution)
                .where(or_(
                    Execution.status == "queued",
                    (Execution.status == "running") & (Execution.lease_expires_at < now),
                ))
                .order_by(Execution.created_at.asc())
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            execution = await db.scalar(query)
            if not execution:
                return None
            recovered = execution.status == "running"
            execution.attempt_count += 1
            if execution.attempt_count > execution.max_attempts:
                execution.status = "failed"
                execution.version += 1
                execution.error = "Execution exceeded its worker recovery attempt limit"
                execution.finished_at = now
                execution.lease_expires_at = None
                db.add(DeadLetterJob(
                    organization_id=execution.organization_id,
                    execution_id=execution.id,
                    reason=execution.error,
                    category="worker_lost",
                    payload={"attempt_count": execution.attempt_count},
                ))
                await record_execution_event_with_outbox(
                    db,
                    organization_id=execution.organization_id,
                    execution_id=execution.id,
                    event_type="execution.failed",
                    message=execution.error,
                )
                return None

            prior_leases = (await db.scalars(
                select(ExecutionLease).where(
                    ExecutionLease.execution_id == execution.id,
                    ExecutionLease.status == "active",
                )
            )).all()
            for lease in prior_leases:
                lease.status = "expired"
                lease.released_at = now

            new_token = int(execution.fencing_token or 0) + 1
            lease_exp = now + timedelta(minutes=2)
            execution.status = "running"
            execution.version += 1
            execution.fencing_token = new_token
            execution.worker_id = WORKER_INSTANCE_ID
            execution.started_at = execution.started_at or now
            execution.lease_expires_at = lease_exp
            db.add(ExecutionLease(
                organization_id=execution.organization_id,
                execution_id=execution.id,
                worker_id=WORKER_INSTANCE_ID,
                fencing_token=new_token,
                status="active",
                expires_at=lease_exp,
            ))
            await record_execution_event_with_outbox(
                db,
                organization_id=execution.organization_id,
                execution_id=execution.id,
                event_type="execution.recovered" if recovered else "execution.started",
                message="Worker reclaimed expired execution" if recovered else "Worker claimed execution",
                payload={"worker_id": WORKER_INSTANCE_ID, "attempt": execution.attempt_count, "fencing_token": new_token},
            )
            return execution.id


async def _load_orchestrator_tree(
    db,
    *,
    orch_id: str,
    project_id: str,
    agent_map: dict[str, AgentRecord],
    visited: set[str],
    depth: int = 0,
) -> Orchestrator:
    if depth > 4 or orch_id in visited:
        raise ValueError("Orchestrator hierarchy cycle or depth limit exceeded")
    visited.add(orch_id)
    rec = await db.get(OrchestratorRecord, orch_id)
    if not rec or rec.project_id != project_id:
        raise ValueError(f"Orchestrator '{orch_id}' missing")
    cfg = dict(rec.config or {})
    agents = []
    for aid in cfg.get("agent_ids", []):
        if aid not in agent_map:
            raise ValueError(f"Agent '{aid}' missing in project")
        agents.append(agent_from_record(agent_map[aid]))
    children = []
    for cid in cfg.get("child_orchestrator_ids", []):
        children.append(await _load_orchestrator_tree(
            db, orch_id=cid, project_id=project_id, agent_map=agent_map, visited=visited, depth=depth + 1
        ))
    return Orchestrator(
        name=rec.name,
        agents=agents,
        strategy=rec.strategy,  # type: ignore[arg-type]
        max_concurrency=int(cfg.get("max_concurrency", 4)),
        adaptive=bool(cfg.get("adaptive", True)),
        delegation_enabled=bool(cfg.get("delegation_enabled", True)),
        failure_policy=cfg.get("failure_policy", "fail_fast"),
        children=children,
        orchestrator_id=rec.id,
    )


async def _process_execution(execution_id: str) -> None:
    t0 = time.perf_counter()
    async with SessionLocal() as db:
        execution = await db.scalar(
            select(Execution).options(selectinload(Execution.project)).where(Execution.id == execution_id)
        )
        if not execution or execution.status == "cancelled":
            return
        org_id = execution.organization_id
        project_id = execution.project_id
        project_name = execution.project.name
        task = execution.input_text
        claim_token = int(execution.fencing_token or 0)
        claim_worker = execution.worker_id
        approved_nodes = set(execution.approved_nodes or [])
        workflow_snapshot = (execution.extra_metadata or {}).get("workflow_snapshot")

        all_agents = (await db.scalars(select(AgentRecord).where(AgentRecord.project_id == project_id))).all()
        agent_map = {a.id: a for a in all_agents}

        providers = await build_provider_registry(db, organization_id=org_id, project_id=project_id)
        tools = await build_tool_registry(db, organization_id=org_id, project_id=project_id)

        pg_mem = PgMemoryStore(db, project_id=project_id, execution_id=execution_id)
        recalled_items = await pg_mem.search(scope=project_name, query=task, tenant_id=org_id, limit=4)
        memory_context = "\n".join(f"[{m.kind}] {m.content}" for m in recalled_items) if recalled_items else ""

        orchestrator: Orchestrator | None = None
        if not workflow_snapshot:
            if not execution.orchestrator_id:
                execution.status = "failed"
                execution.error = "Execution has neither orchestrator_id nor workflow_snapshot"
                execution.finished_at = datetime.now(timezone.utc)
                execution.lease_expires_at = None
                await db.commit()
                return
            try:
                orchestrator = await _load_orchestrator_tree(
                    db,
                    orch_id=execution.orchestrator_id,
                    project_id=project_id,
                    agent_map=agent_map,
                    visited=set(),
                )
            except Exception as exc:
                execution.status = "failed"
                execution.error = str(exc)
                execution.finished_at = datetime.now(timezone.utc)
                execution.lease_expires_at = None
                await record_execution_event_with_outbox(
                    db, organization_id=org_id, execution_id=execution.id,
                    event_type="execution.failed", message=execution.error,
                )
                await db.commit()
                return

        prior_cps = (await db.scalars(
            select(ExecutionCheckpoint)
            .where(ExecutionCheckpoint.execution_id == execution_id)
            .order_by(ExecutionCheckpoint.step_index.asc())
        )).all()
        active_strategy_rec = await db.scalar(
            select(StrategyRegistryRecord)
            .where(
                StrategyRegistryRecord.organization_id == org_id,
                StrategyRegistryRecord.status == "active",
            )
            .order_by(StrategyRegistryRecord.version.desc())
        )
        await db.commit()

    cp_store = DbCheckpointStore(organization_id=org_id, execution_id=execution_id)
    runtime = Engine(name=project_name, providers=providers, tools=tools, memory=False, checkpoint_store=cp_store)
    if active_strategy_rec and active_strategy_rec.weights:
        saved_bandit = (active_strategy_rec.metrics or {}).get("bandit_state")
        runtime.meta.bandit.import_state(
            saved_bandit if isinstance(saved_bandit, dict) else {"weights": active_strategy_rec.weights}
        )

    for cp_row in prior_cps:
        if cp_row.expires_at and _as_utc(cp_row.expires_at) <= datetime.now(timezone.utc):
            continue
        snap = cp_row.state_snapshot or {}
        node_outputs = {
            nid: AgentResult.model_validate(val)
            for nid, val in (snap.get("node_outputs") or {}).items()
        }
        cp_store.seed_cached(Checkpoint(
            id=cp_row.id,
            execution_id=execution_id,
            schema_version=cp_row.schema_version,
            checkpoint_type=cp_row.checkpoint_type,  # type: ignore[arg-type]
            step_index=cp_row.step_index,
            completed_nodes=list(cp_row.completed_nodes or []),
            skipped_nodes=list(cp_row.skipped_nodes or []),
            failed_nodes=list(cp_row.failed_nodes or []),
            pending_approval_node=cp_row.pending_approval_node,
            node_outputs=node_outputs,
        ))

    async def persist_event(event):
        async with SessionLocal() as event_db:
            await apply_rls_context(event_db, org_id)
            await record_execution_event_with_outbox(
                event_db,
                organization_id=org_id,
                execution_id=event.execution_id,
                event_type=event.event_type,
                message=event.message[:500],
                payload=event.payload,
                trace_id=event.trace_id,
            )
            node_id = str((event.payload or {}).get("node_id") or "")
            if node_id and event.event_type in {
                "task.started",
                "task.completed",
                "task.failed",
                "task.skipped",
                "task.waiting_approval",
            }:
                status_map = {
                    "task.started": "running",
                    "task.completed": "completed",
                    "task.failed": "failed",
                    "task.skipped": "skipped",
                    "task.waiting_approval": "waiting",
                }
                existing_task = await event_db.scalar(
                    select(ExecutionTask).where(
                        ExecutionTask.execution_id == execution_id,
                        ExecutionTask.node_key == node_id,
                    )
                )
                now_ts = datetime.now(timezone.utc)
                new_status = status_map[event.event_type]
                if not existing_task:
                    event_db.add(ExecutionTask(
                        organization_id=org_id,
                        execution_id=execution_id,
                        node_key=node_id,
                        name=event.message[:160],
                        node_type=str((event.payload or {}).get("type") or "agent"),
                        status=new_status,
                        attempt=int((event.payload or {}).get("attempts", 1) or 1),
                        fencing_token=claim_token,
                        worker_id=claim_worker,
                        error=str((event.payload or {}).get("error") or "") or None,
                        started_at=now_ts if new_status == "running" else None,
                        finished_at=now_ts if new_status in {"completed", "failed", "skipped"} else None,
                    ))
                else:
                    existing_task.status = new_status
                    existing_task.fencing_token = claim_token
                    existing_task.worker_id = claim_worker
                    if new_status == "running" and not existing_task.started_at:
                        existing_task.started_at = now_ts
                    if new_status in {"completed", "failed", "skipped"}:
                        existing_task.finished_at = now_ts
                    if (event.payload or {}).get("error"):
                        existing_task.error = str(event.payload["error"])[:2000]
            await event_db.commit()

    runtime.events.subscribe(persist_event)
    stop_hb = asyncio.Event()

    async def _watch_and_renew() -> None:
        while not stop_hb.is_set():
            try:
                async with SessionLocal() as hb_db:
                    row = await hb_db.get(Execution, execution_id)
                    if not row or row.worker_id != claim_worker or int(row.fencing_token or 0) != claim_token:
                        runtime.cancel(execution_id)
                        return
                    if row.status == "cancelled":
                        runtime.cancel(execution_id)
                        return
                    if row.status != "running":
                        return
                    new_exp = datetime.now(timezone.utc) + timedelta(minutes=2)
                    row.lease_expires_at = new_exp
                    active_lease = await hb_db.scalar(select(ExecutionLease).where(
                        ExecutionLease.execution_id == execution_id,
                        ExecutionLease.fencing_token == claim_token,
                        ExecutionLease.status == "active",
                    ))
                    if active_lease:
                        active_lease.expires_at = new_exp
                    await hb_db.commit()
            except Exception:
                logger.exception("Heartbeat failure for %s", execution_id)
            try:
                await asyncio.wait_for(stop_hb.wait(), timeout=15)
            except asyncio.TimeoutError:
                pass

    hb_task = asyncio.create_task(_watch_and_renew())
    try:
        effective_context = ("Relevant prior ACO memory:\n" + memory_context) if memory_context else ""
        if workflow_snapshot:
            wf = Workflow.model_validate({"id": execution.workflow_id or execution_id, "name": f"wf-{execution_id[:8]}", **workflow_snapshot})
            agents_dict = {aid: agent_from_record(rec) for aid, rec in agent_map.items()}
            wf_context = task + ("\n\n" + effective_context if effective_context else "")
            result = await runtime.execute_workflow(
                wf,
                agents=agents_dict,
                context=wf_context,
                execution_id=execution_id,
                approved_nodes=approved_nodes,
            )
        else:
            assert orchestrator is not None
            result = await runtime.run(
                task,
                orchestrator=orchestrator,
                execution_id=execution_id,
                tenant_id=org_id,
                approved_nodes=approved_nodes,
                extra_context=memory_context,
            )

        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        in_tok = int(result.usage.get("input_tokens", 0) or 0)
        out_tok = int(result.usage.get("output_tokens", 0) or 0)
        total_tok = in_tok + out_tok
        cost_usd = float(result.usage.get("estimated_cost_usd", 0.0) or 0.0)

        async with SessionLocal() as finish_db:
            row = await finish_db.get(Execution, execution_id)
            # Fencing token enforcement: stale workers cannot commit or overwrite newer claims
            if (
                not row
                or row.status == "cancelled"
                or row.worker_id != claim_worker
                or int(row.fencing_token or 0) != claim_token
            ):
                logger.warning("Rejected stale commit for %s (token=%s)", execution_id, claim_token)
                return

            now = datetime.now(timezone.utc)
            row.status = result.status.value
            row.version += 1
            row.strategy = result.strategy
            row.output_text = result.output
            row.error = result.error
            row.total_tokens = total_tok
            row.estimated_cost_usd = cost_usd
            row.duration_ms = elapsed_ms
            row.lease_expires_at = None
            if result.status != ExecutionStatus.WAITING_APPROVAL:
                row.finished_at = now

            active_lease = await finish_db.scalar(select(ExecutionLease).where(
                ExecutionLease.execution_id == execution_id,
                ExecutionLease.fencing_token == claim_token,
                ExecutionLease.status == "active",
            ))
            if active_lease:
                active_lease.status = "released"
                active_lease.released_at = now

            last_cp_id = result.checkpoints[-1].id if result.checkpoints else None
            last_cp = result.checkpoints[-1] if result.checkpoints else None
            failed_set = set(last_cp.failed_nodes if last_cp else [])
            skipped_set = set(last_cp.skipped_nodes if last_cp else [])

            for idx, (node_key, agent_res) in enumerate(result.node_results.items()):
                node_status = "failed" if node_key in failed_set else ("skipped" if node_key in skipped_set else "completed")
                task_rec = await finish_db.scalar(
                    select(ExecutionTask).where(
                        ExecutionTask.execution_id == execution_id,
                        ExecutionTask.node_key == node_key,
                    )
                )
                if not task_rec:
                    task_rec = ExecutionTask(
                        organization_id=org_id,
                        execution_id=execution_id,
                        node_key=node_key,
                        name=agent_res.agent_name,
                        agent_id=agent_res.agent_id if len(agent_res.agent_id) <= 36 else None,
                        status=node_status,
                        attempt=agent_res.attempts,
                        priority=idx,
                        fencing_token=claim_token,
                        checkpoint_id=last_cp_id,
                        worker_id=claim_worker,
                        output_text=agent_res.output,
                        started_at=agent_res.started_at,
                        finished_at=agent_res.finished_at,
                    )
                    finish_db.add(task_rec)
                    await finish_db.flush()
                else:
                    task_rec.name = agent_res.agent_name
                    task_rec.agent_id = agent_res.agent_id if len(agent_res.agent_id) <= 36 else task_rec.agent_id
                    task_rec.status = node_status
                    task_rec.attempt = agent_res.attempts
                    task_rec.priority = idx
                    task_rec.fencing_token = claim_token
                    task_rec.checkpoint_id = last_cp_id
                    task_rec.worker_id = claim_worker
                    task_rec.output_text = agent_res.output
                    task_rec.started_at = agent_res.started_at
                    task_rec.finished_at = agent_res.finished_at

                existing_step = await finish_db.scalar(
                    select(ExecutionStep).where(
                        ExecutionStep.execution_id == execution_id,
                        ExecutionStep.task_id == task_rec.id,
                    )
                )
                if not existing_step:
                    lat = (agent_res.finished_at - agent_res.started_at).total_seconds() * 1000.0
                    finish_db.add(ExecutionStep(
                        organization_id=org_id,
                        execution_id=execution_id,
                        task_id=task_rec.id,
                        step_index=idx,
                        step_type="agent_turn",
                        actor=agent_res.agent_name,
                        input_tokens=agent_res.input_tokens or 0,
                        output_tokens=agent_res.output_tokens or 0,
                        cost_usd=agent_res.estimated_cost_usd or 0.0,
                        latency_ms=round(lat, 2),
                    ))

            for cp in result.checkpoints:
                existing_cp = await finish_db.get(ExecutionCheckpoint, cp.id)
                if not existing_cp:
                    snap_dict = cp.model_dump(mode="json")
                    obj_key = await object_storage.put_text(
                        f"checkpoints/{org_id}/{execution_id}/{cp.id}.json",
                        json.dumps(snap_dict),
                    )
                    finish_db.add(ExecutionCheckpoint(
                        id=cp.id,
                        organization_id=org_id,
                        execution_id=execution_id,
                        schema_version=cp.schema_version,
                        checkpoint_type=cp.checkpoint_type,
                        step_index=cp.step_index,
                        completed_nodes=cp.completed_nodes,
                        skipped_nodes=cp.skipped_nodes,
                        failed_nodes=cp.failed_nodes,
                        pending_approval_node=cp.pending_approval_node,
                        state_snapshot={"node_outputs": snap_dict.get("node_outputs", {})},
                        object_key=obj_key,
                        expires_at=cp.expires_at,
                    ))

            if orchestrator is not None:
                finish_db.add(CoordinationEvent(
                    organization_id=org_id,
                    execution_id=execution_id,
                    orchestrator_id=orchestrator.orchestrator_id,
                    event_type=f"coordination.{result.strategy}",
                    conflict_resolution_mode="evidence",
                    detail={"children": len(orchestrator.children), "agents": len(orchestrator.agents)},
                ))
                for child in orchestrator.children:
                    finish_db.add(DelegationRecord(
                        organization_id=org_id,
                        execution_id=execution_id,
                        from_orchestrator_id=orchestrator.orchestrator_id,
                        to_orchestrator_id=child.orchestrator_id,
                        task_summary=task[:300],
                        status=result.status.value,
                        completed_at=now,
                    ))

            if result.status == ExecutionStatus.COMPLETED:
                artifact_uri = await object_storage.put_text(
                    f"results/{org_id}/{execution_id}.json",
                    json.dumps(result.model_dump(mode="json")),
                )
                eval_dict = result.evaluation.model_dump(mode="json") if result.evaluation else {}
                eval_score = result.evaluation.quality_score if result.evaluation else None
                finish_db.add(ExecutionResultRecord(
                    organization_id=org_id,
                    execution_id=execution_id,
                    output_text=result.output,
                    evaluation_score=eval_score,
                    evaluation_report=eval_dict,
                    artifact_uri=artifact_uri,
                ))
                if total_tok > 0:
                    finish_db.add(UsageRecord(
                        organization_id=org_id,
                        project_id=project_id,
                        execution_id=execution_id,
                        provider="runtime",
                        model=result.strategy,
                        input_tokens=in_tok,
                        output_tokens=out_tok,
                        cost_usd=cost_usd,
                    ))
                finish_db.add(ExecutionFeedback(
                    organization_id=org_id,
                    execution_id=execution_id,
                    strategy=result.strategy.removeprefix("hierarchical-"),
                    reward=eval_score if eval_score is not None else 0.8,
                    success=True,
                    latency_ms=elapsed_ms,
                    tokens=total_tok,
                ))
                exported_bandit = runtime.meta.bandit.export_state()
                latest_strat = await finish_db.scalar(
                    select(StrategyRegistryRecord)
                    .where(
                        StrategyRegistryRecord.organization_id == org_id,
                        StrategyRegistryRecord.status == "active",
                    )
                    .order_by(StrategyRegistryRecord.version.desc())
                )
                if latest_strat:
                    latest_strat.weights = exported_bandit.get("weights", latest_strat.weights)
                    latest_strat.metrics = {
                        **(latest_strat.metrics or {}),
                        "samples": int((latest_strat.metrics or {}).get("samples", 0)) + 1,
                        "last_strategy": result.strategy,
                        "last_reward": round(float(eval_score if eval_score is not None else 0.8), 4),
                        "bandit_state": exported_bandit,
                    }
                else:
                    finish_db.add(StrategyRegistryRecord(
                        organization_id=org_id,
                        name="contextual-bandit",
                        version=1,
                        status="active",
                        weights=exported_bandit.get("weights", {}),
                        metrics={
                            "samples": 1,
                            "last_reward": round(float(eval_score if eval_score is not None else 0.8), 4),
                            "bandit_state": exported_bandit,
                        },
                    ))
                if result.output:
                    pg_mem_write = PgMemoryStore(finish_db, project_id=project_id, execution_id=execution_id)
                    await pg_mem_write.add(
                        scope=project_name,
                        kind=MemoryKind.EPISODIC,
                        content=result.output[:8000],
                        tenant_id=org_id,
                        importance=eval_score if eval_score is not None else 0.6,
                        metadata={"strategy": result.strategy, "execution_id": execution_id},
                    )
            elif result.status == ExecutionStatus.FAILED:
                await create_notification(
                    finish_db,
                    organization_id=org_id,
                    title="Execution failed",
                    body=f"Execution {execution_id[:8]} failed: {(result.error or '')[:200]}",
                    severity="error",
                )

            await dispatch_webhooks(
                finish_db,
                organization_id=org_id,
                event_type=f"execution.{result.status.value}",
                payload={"execution_id": execution_id, "status": result.status.value, "strategy": result.strategy},
            )
            await finish_db.commit()
    except Exception as exc:
        logger.exception("Execution %s failed", execution_id)
        async with SessionLocal() as finish_db:
            row = await finish_db.get(Execution, execution_id)
            if (
                row
                and row.status != "cancelled"
                and row.worker_id == claim_worker
                and int(row.fencing_token or 0) == claim_token
            ):
                row.status = "failed"
                row.version += 1
                row.error = f"{type(exc).__name__}: {exc}"[:4000]
                row.finished_at = datetime.now(timezone.utc)
                row.lease_expires_at = None
                await record_execution_event_with_outbox(
                    finish_db,
                    organization_id=org_id,
                    execution_id=row.id,
                    event_type="execution.failed",
                    message="Worker execution failed",
                    payload={"error": row.error},
                )
                await finish_db.commit()
    finally:
        stop_hb.set()
        await asyncio.gather(hb_task, return_exceptions=True)


async def process_execution(execution_id: str) -> None:
    await upsert_worker_heartbeat(active_executions=1)
    try:
        await _process_execution(execution_id)
    finally:
        await upsert_worker_heartbeat(active_executions=0)


async def main() -> None:
    max_slots = max(1, settings.worker_max_concurrency)
    logger.info("ACO worker %s started (concurrency=%s)", WORKER_INSTANCE_ID, max_slots)
    await upsert_worker_heartbeat(active_executions=0, status="online")
    active_tasks: set[asyncio.Task[None]] = set()
    stream_cursor = "$"

    async def _run_slot(exec_id: str) -> None:
        try:
            await _process_execution(exec_id)
        finally:
            await upsert_worker_heartbeat(active_executions=max(0, len(active_tasks) - 1))

    while True:
        try:
            done_tasks = {t for t in active_tasks if t.done()}
            for dt in done_tasks:
                active_tasks.discard(dt)
                try:
                    dt.result()
                except Exception:
                    logger.exception("Concurrent worker task failed")

            claimed_any = False
            while len(active_tasks) < max_slots:
                execution_id = await claim_one()
                if not execution_id:
                    break
                claimed_any = True
                task = asyncio.create_task(_run_slot(execution_id))
                active_tasks.add(task)
                await upsert_worker_heartbeat(active_executions=len(active_tasks), status="online")

            if not claimed_any and len(active_tasks) < max_slots:
                await upsert_worker_heartbeat(active_executions=len(active_tasks), status="online")
                _, stream_cursor = await event_hub.wait_for_stream_job(
                    last_id=stream_cursor,
                    block_ms=int(max(0.2, settings.execution_poll_seconds) * 1000),
                )
                if not event_hub.redis_available:
                    await asyncio.sleep(settings.execution_poll_seconds)
            else:
                await asyncio.sleep(0.1)
        except asyncio.CancelledError:
            for t in active_tasks:
                t.cancel()
            if active_tasks:
                await asyncio.gather(*active_tasks, return_exceptions=True)
            await upsert_worker_heartbeat(active_executions=0, status="stopped")
            raise
        except Exception:
            logger.exception("Worker loop error")
            await asyncio.sleep(max(settings.execution_poll_seconds, 2))


if __name__ == "__main__":
    asyncio.run(main())
