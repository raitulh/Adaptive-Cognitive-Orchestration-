from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from aco.agents import Agent, AgentMailbox
from aco.errors import CancellationError
from aco.evaluation.verifier import VerificationEngine
from aco.events import EventBus
from aco.learning.bandit import RewardConfig, StrategyPolicy
from aco.memory.store import InMemoryStore, MemoryBackend
from aco.meta_orchestrator import MetaOrchestrator
from aco.models import (
    Execution,
    ExecutionEvent,
    ExecutionResult,
    ExecutionStatus,
    MemoryKind,
    Policy,
    Workflow,
)
from aco.observability.telemetry import TelemetryRecorder
from aco.orchestrators import Orchestrator
from aco.providers.registry import ProviderRegistry
from aco.recovery.recovery import CheckpointStore, RecoveryEngine
from aco.scheduler.scheduler import TaskScheduler
from aco.state_machine import validate_execution_transition
from aco.tools.base import ToolRegistry


class Engine:
    """Independent Adaptive Cognitive Orchestration runtime."""

    def __init__(
        self,
        name: str = "aco-project",
        *,
        providers: ProviderRegistry | None = None,
        tools: ToolRegistry | None = None,
        events: EventBus | None = None,
        memory_store: MemoryBackend | None = None,
        checkpoint_store: CheckpointStore | None = None,
        adaptive: bool = True,
        memory: bool = True,
        max_concurrency: int = 8,
        rate_per_second: float | None = None,
        policy: Policy | None = None,
        reward_config: RewardConfig | None = None,
    ) -> None:
        self.name = name
        self.providers = providers or ProviderRegistry()
        self.tools = tools or ToolRegistry()
        self.events = events or EventBus()
        self.adaptive = adaptive
        self.memory_enabled = memory
        self.memory_store: MemoryBackend | None = memory_store or (InMemoryStore() if memory else None)
        self.max_concurrency = max_concurrency
        self.policy = policy or Policy(max_concurrency=max_concurrency)
        self.reward_config = reward_config or RewardConfig()
        self.telemetry = TelemetryRecorder()
        self.recovery = RecoveryEngine(checkpoint_store=checkpoint_store)
        self.scheduler = TaskScheduler(
            max_concurrency=max_concurrency,
            rate_per_second=rate_per_second,
            recovery=self.recovery,
            telemetry=self.telemetry,
        )
        self.meta = MetaOrchestrator()
        self.verifier = VerificationEngine()
        self.mailbox = AgentMailbox()
        self.executions: dict[str, Execution] = {}
        self.strategy_policy = StrategyPolicy()
        self._entered = False

    async def __aenter__(self) -> "Engine":
        self._entered = True
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        self._entered = False

    async def _emit(
        self,
        execution_id: str,
        event_type: str,
        message: str,
        payload: dict[str, Any] | None = None,
    ) -> None:
        ev = ExecutionEvent(
            execution_id=execution_id,
            event_type=event_type,
            message=message,
            payload=payload or {},
            trace_id=execution_id,
        )
        if execution_id in self.executions:
            self.executions[execution_id].events.append(ev)
        await self.events.publish(ev)

    def _transition_execution(self, execution_id: str, target: ExecutionStatus) -> None:
        rec = self.executions.get(execution_id)
        if rec is None:
            return
        if rec.status == target:
            return
        rec.status = validate_execution_transition(rec.status, target)
        rec.version += 1
        rec.updated_at = datetime.now(timezone.utc)

    def cancel(self, execution_id: str) -> None:
        self.scheduler.cancel(execution_id)

    async def resume(
        self,
        execution_id: str,
        *,
        orchestrator: Orchestrator,
        tenant_id: str = "default",
        approved_nodes: set[str] | None = None,
    ) -> ExecutionResult:
        """Resume an execution from its latest checkpoint (including post-approval)."""
        rec = self.executions.get(execution_id)
        if rec is None:
            raise KeyError(f"Unknown execution: {execution_id}")
        self._transition_execution(execution_id, ExecutionStatus.RECOVERING)
        return await self.run(
            rec.input_task,
            orchestrator=orchestrator,
            execution_id=execution_id,
            tenant_id=tenant_id,
            approved_nodes=approved_nodes,
        )

    async def run(
        self,
        task: str,
        *,
        orchestrator: Orchestrator,
        execution_id: str | None = None,
        tenant_id: str = "default",
        approved_nodes: set[str] | None = None,
        extra_context: str = "",
        evaluate: bool = True,
        _root: bool = True,
    ) -> ExecutionResult:
        execution_id = execution_id or str(uuid4())
        started = datetime.now(timezone.utc)
        t0 = time.perf_counter()

        if _root:
            if execution_id not in self.executions:
                self.executions[execution_id] = Execution(
                    id=execution_id,
                    project_name=self.name,
                    input_task=task,
                    status=ExecutionStatus.CREATED,
                    strategy=orchestrator.strategy,
                )
            self._transition_execution(execution_id, ExecutionStatus.PLANNING)
            await self._emit(execution_id, "execution.started", "Execution started", {"task": task[:500]})

        memory_parts: list[str] = []
        if extra_context.strip():
            memory_parts.append(extra_context.strip())
        if self.memory_store is not None:
            recalled = await self.memory_store.search(
                scope=self.name,
                query=task,
                tenant_id=tenant_id,
                limit=4,
            )
            if recalled:
                memory_parts.append("\n".join(f"[{item.kind}] {item.content}" for item in recalled))
        memory_context = "\n".join(memory_parts)
        task_context = task + ("\n\nRelevant prior ACO memory:\n" + memory_context if memory_context else "")

        plan, features = self.meta.analyze_and_select(
            task,
            orchestrator=orchestrator,
            adaptive=self.adaptive,
            policy=self.policy,
        )
        strategy = plan.selected_strategy
        if _root:
            self.executions[execution_id].plan = plan
            self.executions[execution_id].strategy = strategy
            self._transition_execution(execution_id, ExecutionStatus.VALIDATED)
            self._transition_execution(execution_id, ExecutionStatus.RUNNING)
            await self._emit(
                execution_id,
                "execution.planned",
                f"Planned strategy '{strategy}' ({plan.intent}, complexity={plan.complexity:.2f})",
                {"strategy": strategy, "intent": plan.intent, "complexity": plan.complexity},
            )

        try:
            outputs: list[str] = []
            node_results = {}
            checkpoints = []
            usage_totals: dict[str, Any] = {"input_tokens": 0, "output_tokens": 0, "estimated_cost_usd": 0.0}

            if orchestrator.agents:
                workflow = self.meta.coordinator.build_workflow(
                    task,
                    orchestrator=orchestrator,
                    strategy=strategy,
                    execution_id=execution_id,
                    require_approval=plan.requires_approval and _root,
                )
                wf_result = await self.scheduler.execute_workflow(
                    workflow,
                    agents={agent.config.id: agent for agent in orchestrator.agents},
                    providers=self.providers,
                    tools=self.tools,
                    emit=self._emit,
                    context=task_context,
                    execution_id=execution_id,
                    approved_nodes=approved_nodes,
                )
                if wf_result.status == ExecutionStatus.WAITING_APPROVAL:
                    if _root:
                        self._transition_execution(execution_id, ExecutionStatus.WAITING_APPROVAL)
                        self.executions[execution_id].checkpoints = wf_result.checkpoints
                    return wf_result

                node_results = wf_result.node_results
                checkpoints = wf_result.checkpoints
                usage_totals = dict(wf_result.usage)
                outputs = [item.output for item in node_results.values()]

                if wf_result.status == ExecutionStatus.FAILED:
                    if _root:
                        self._transition_execution(execution_id, ExecutionStatus.FAILED)
                        self.executions[execution_id].checkpoints = checkpoints
                        await self._emit(
                            execution_id,
                            "execution.failed",
                            wf_result.error or "Partial execution failed",
                            {"error": wf_result.error or ""},
                        )
                    wf_result.plan = plan
                    wf_result.output = "\n\n---\n\n".join(outputs)
                    return wf_result

            if orchestrator.children:
                child_outputs: list[str] = []
                if strategy in {"parallel", "collaborative"}:
                    child_results = await asyncio.gather(*(
                        self.run(
                            task + ("\n\nParent context:\n" + "\n".join(outputs) if outputs else ""),
                            orchestrator=child,
                            execution_id=execution_id,
                            tenant_id=tenant_id,
                            approved_nodes=approved_nodes,
                            evaluate=False,
                            _root=False,
                        )
                        for child in orchestrator.children
                    ))
                    failed_child = next((item for item in child_results if item.status != ExecutionStatus.COMPLETED), None)
                    if failed_child:
                        raise RuntimeError(f"Child orchestrator failed: {failed_child.error or failed_child.status.value}")
                    child_outputs = [item.output for item in child_results]
                    for cr in child_results:
                        usage_totals["input_tokens"] += int(cr.usage.get("input_tokens", 0) or 0)
                        usage_totals["output_tokens"] += int(cr.usage.get("output_tokens", 0) or 0)
                else:
                    carry = "\n".join(outputs)
                    for child in orchestrator.children:
                        child_result = await self.run(
                            task + ("\n\nParent context:\n" + carry if carry else ""),
                            orchestrator=child,
                            execution_id=execution_id,
                            tenant_id=tenant_id,
                            approved_nodes=approved_nodes,
                            evaluate=False,
                            _root=False,
                        )
                        if child_result.status != ExecutionStatus.COMPLETED:
                            raise RuntimeError(f"Child orchestrator failed: {child_result.error or child_result.status.value}")
                        child_outputs.append(child_result.output)
                        usage_totals["input_tokens"] += int(child_result.usage.get("input_tokens", 0) or 0)
                        usage_totals["output_tokens"] += int(child_result.usage.get("output_tokens", 0) or 0)
                        carry = child_result.output
                outputs.extend(child_outputs)
                if not strategy.startswith("hierarchical"):
                    strategy = f"hierarchical-{strategy}"

            final_output = "\n\n---\n\n".join(outputs)
            finished = datetime.now(timezone.utc)
            res = ExecutionResult(
                execution_id=execution_id,
                status=ExecutionStatus.COMPLETED,
                output=final_output,
                strategy=strategy,
                node_results=node_results,
                checkpoints=checkpoints,
                plan=plan,
                started_at=started,
                finished_at=finished,
                usage=usage_totals,
            )

            if evaluate and _root:
                report = self.verifier.evaluate(
                    res,
                    budget_max_tokens=self.policy.budget_max_tokens,
                )
                res.evaluation = report
                base_strategy = strategy.removeprefix("hierarchical-")
                if base_strategy in self.meta.bandit.strategies:
                    elapsed_ms = (time.perf_counter() - t0) * 1000.0
                    total_tok = int(usage_totals.get("input_tokens", 0)) + int(usage_totals.get("output_tokens", 0))
                    cost_usd = float(usage_totals.get("estimated_cost_usd", 0.0) or 0.0)
                    computed_reward = self.reward_config.compute_reward(
                        quality=report.quality_score,
                        cost_usd=cost_usd,
                        latency_ms=elapsed_ms,
                        failed=not report.passed,
                    )
                    self.meta.bandit.record(
                        base_strategy,
                        computed_reward,
                        features=features,
                        context=plan.intent,
                        latency_ms=elapsed_ms,
                        cost_usd=cost_usd,
                        tokens=total_tok,
                        succeeded=report.passed,
                    )

            if self.memory_store is not None and res.output and _root:
                await self.memory_store.add(
                    scope=self.name,
                    kind=MemoryKind.EPISODIC,
                    content=res.output,
                    tenant_id=tenant_id,
                    importance=res.evaluation.quality_score if res.evaluation else 0.5,
                    metadata={"execution_id": execution_id, "strategy": strategy, "status": res.status.value},
                )

            if _root:
                self._transition_execution(execution_id, ExecutionStatus.COMPLETED)
                self.executions[execution_id].result = res
                self.executions[execution_id].checkpoints = checkpoints
                await self._emit(execution_id, "execution.completed", "Execution completed", {"strategy": strategy})
            return res

        except CancellationError as exc:
            if _root:
                self._transition_execution(execution_id, ExecutionStatus.CANCELLED)
                await self._emit(execution_id, "execution.cancelled", "Execution cancelled", {"error": str(exc)[:500]})
            return ExecutionResult(
                execution_id=execution_id,
                status=ExecutionStatus.CANCELLED,
                strategy=strategy,
                plan=plan,
                error=str(exc),
                failure_category=self.recovery.classify_failure(exc),
                started_at=started,
                finished_at=datetime.now(timezone.utc),
            )
        except Exception as exc:
            category = self.recovery.classify_failure(exc)
            target_state = (
                ExecutionStatus.TIMED_OUT
                if category.value == "timeout"
                else ExecutionStatus.FAILED
            )
            if _root:
                self._transition_execution(execution_id, target_state)
                await self._emit(
                    execution_id,
                    "execution.failed",
                    "Execution failed",
                    {"error": str(exc)[:1000], "category": category.value},
                )
            return ExecutionResult(
                execution_id=execution_id,
                status=target_state,
                strategy=strategy,
                plan=plan,
                error=f"{type(exc).__name__}: {exc}",
                failure_category=category,
                started_at=started,
                finished_at=datetime.now(timezone.utc),
            )

    def record_strategy_feedback(self, strategy: str, reward: float) -> None:
        """Record an externally evaluated reward (0–1) for a chosen strategy."""
        clean = strategy.removeprefix("hierarchical-")
        if clean in self.strategy_policy.strategies:
            self.strategy_policy.update(clean, reward)
        if clean in self.meta.bandit.strategies:
            self.meta.bandit.record(clean, reward)

    async def execute_workflow(
        self,
        workflow: Workflow,
        *,
        agents: dict[str, Agent],
        context: str = "",
        execution_id: str | None = None,
        approved_nodes: set[str] | None = None,
    ) -> ExecutionResult:
        execution_id = execution_id or str(uuid4())
        res = await self.scheduler.execute_workflow(
            workflow,
            agents=agents,
            providers=self.providers,
            tools=self.tools,
            emit=self._emit,
            context=context,
            execution_id=execution_id,
            approved_nodes=approved_nodes,
        )
        res.output = "\n\n---\n\n".join(r.output for r in res.node_results.values())
        if res.status == ExecutionStatus.COMPLETED:
            res.evaluation = self.verifier.evaluate(res)
        return res
