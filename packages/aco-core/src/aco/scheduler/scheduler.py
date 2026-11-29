from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from aco.errors import ApprovalRequiredError, CancellationError, ExecutionError
from aco.graph.dag import DAG
from aco.models import AgentResult, ExecutionResult, ExecutionStatus, TaskNode, TaskStatus, Workflow
from aco.observability.telemetry import TelemetryRecorder
from aco.providers.registry import ProviderRegistry
from aco.recovery.recovery import RecoveryEngine
from aco.state_machine import validate_task_transition
from aco.tools.base import ToolRegistry


class AsyncRateLimiter:
    """Token-bucket rate limiter for provider/task dispatch throttling."""

    def __init__(self, rate_per_second: float | None = None, burst: int = 8) -> None:
        self.rate = rate_per_second
        self.capacity = float(max(1, burst))
        self.tokens = self.capacity
        self.updated_at = time.monotonic()
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        if not self.rate or self.rate <= 0:
            return
        while True:
            async with self._lock:
                now = time.monotonic()
                elapsed = now - self.updated_at
                self.updated_at = now
                self.tokens = min(self.capacity, self.tokens + elapsed * self.rate)
                if self.tokens >= 1.0:
                    self.tokens -= 1.0
                    return
                wait_for = (1.0 - self.tokens) / self.rate
            await asyncio.sleep(min(0.25, max(0.01, wait_for)))


@dataclass
class DeadLetterEntry:
    execution_id: str
    node_id: str
    node_name: str
    error: str
    category: str
    attempts: int
    recorded_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


EmitCallback = Callable[[str, str, str, dict[str, Any] | None], Awaitable[None]]


class TaskScheduler:
    """Non-blocking event-driven priority DAG scheduler with task state validation, checkpoints, and DLQ."""

    def __init__(
        self,
        *,
        max_concurrency: int = 8,
        rate_per_second: float | None = None,
        recovery: RecoveryEngine | None = None,
        telemetry: TelemetryRecorder | None = None,
    ) -> None:
        self.max_concurrency = max_concurrency
        self.rate_limiter = AsyncRateLimiter(rate_per_second=rate_per_second)
        self.recovery = recovery or RecoveryEngine()
        self.telemetry = telemetry or TelemetryRecorder()
        self.dead_letters: list[DeadLetterEntry] = []
        self._cancel_flags: dict[str, asyncio.Event] = {}

    def cancel(self, execution_id: str) -> None:
        ev = self._cancel_flags.setdefault(execution_id, asyncio.Event())
        ev.set()

    def is_cancelled(self, execution_id: str) -> bool:
        ev = self._cancel_flags.get(execution_id)
        return ev.is_set() if ev else False

    async def execute_workflow(
        self,
        workflow: Workflow,
        *,
        agents: dict[str, Any],
        providers: ProviderRegistry,
        tools: ToolRegistry,
        emit: EmitCallback,
        context: str = "",
        execution_id: str,
        approved_nodes: set[str] | None = None,
        orchestrator_runner: Callable[[str, str, str], Awaitable[str]] | None = None,
    ) -> ExecutionResult:
        cancel_ev = self._cancel_flags.setdefault(execution_id, asyncio.Event())
        started = datetime.now(timezone.utc)
        dag = DAG(workflow)
        concurrency = min(workflow.max_concurrency, workflow.policy.max_concurrency, self.max_concurrency)
        semaphore = asyncio.Semaphore(max(1, concurrency))
        approved_set = set(approved_nodes or set())

        checkpoint = await self.recovery.restore_latest(execution_id)
        results: dict[str, AgentResult] = dict(checkpoint.node_outputs) if checkpoint else {}
        completed_nodes: set[str] = set(checkpoint.completed_nodes) if checkpoint else set()
        skipped_nodes: set[str] = set(checkpoint.skipped_nodes) if checkpoint else set()
        failed_nodes: set[str] = set()
        executed_idempotency: set[str] = set()
        checkpoints = await self.recovery.checkpoints.list_for_execution(execution_id)

        task_states: dict[str, TaskStatus] = {node.id: TaskStatus.PENDING for node in workflow.nodes}
        for nid in completed_nodes:
            if nid in task_states:
                task_states[nid] = TaskStatus.COMPLETED
        for nid in skipped_nodes:
            if nid in task_states:
                task_states[nid] = TaskStatus.SKIPPED

        on_failure_sources: set[str] = {
            edge.source_node_id for edge in workflow.edges if edge.operator == "on_failure"
        }

        def _transition(node_id: str, target: TaskStatus) -> None:
            task_states[node_id] = validate_task_transition(task_states[node_id], target)

        async def _execute_node(node: TaskNode) -> tuple[str, AgentResult | None, str]:
            if cancel_ev.is_set():
                raise CancellationError(f"Execution '{execution_id}' was cancelled")
            if node.id in completed_nodes and node.id in results:
                return node.id, results[node.id], "reused"
            if node.id in skipped_nodes:
                return node.id, None, "skipped"
            if node.idempotency_key and node.idempotency_key in executed_idempotency:
                return node.id, results.get(node.id), "reused"

            _transition(node.id, TaskStatus.READY)

            if not dag.should_execute(
                node,
                completed_outputs=results,
                failed_nodes=failed_nodes,
                skipped_nodes=skipped_nodes,
            ):
                _transition(node.id, TaskStatus.SKIPPED)
                await emit(execution_id, "task.skipped", f"Skipped {node.name}", {"node_id": node.id})
                return node.id, None, "skipped"

            if node.node_type == "human_approval":
                if node.id not in approved_set:
                    _transition(node.id, TaskStatus.WAITING_APPROVAL)
                    await emit(
                        execution_id,
                        "task.waiting_approval",
                        f"Waiting for human approval on {node.name}",
                        {"node_id": node.id},
                    )
                    raise ApprovalRequiredError(
                        f"Human approval required for node '{node.name}'",
                        node_id=node.id,
                    )
                _transition(node.id, TaskStatus.CLAIMED)
                _transition(node.id, TaskStatus.RUNNING)
                res = AgentResult(
                    agent_id="human-approval",
                    agent_name=node.name,
                    output=f"Approved step: {node.name}",
                )
                _transition(node.id, TaskStatus.COMPLETED)
                await emit(execution_id, "task.completed", f"Approved {node.name}", {"node_id": node.id})
                return node.id, res, "completed"

            dependency_context = "\n".join(
                f"{dep}: {results[dep].output}" for dep in node.depends_on if dep in results
            )
            full_context = "\n".join(part for part in (context, dependency_context) if part)

            if node.node_type == "condition":
                _transition(node.id, TaskStatus.CLAIMED)
                _transition(node.id, TaskStatus.RUNNING)
                passed = dag.should_execute(
                    node, completed_outputs=results, failed_nodes=failed_nodes, skipped_nodes=skipped_nodes
                )
                res = AgentResult(
                    agent_id="condition",
                    agent_name=node.name,
                    output="true" if passed else "false",
                )
                _transition(node.id, TaskStatus.COMPLETED)
                await emit(execution_id, "task.completed", f"Evaluated condition {node.name}", {"node_id": node.id})
                return node.id, res, "completed"

            async with semaphore:
                await self.rate_limiter.acquire()
                _transition(node.id, TaskStatus.CLAIMED)
                _transition(node.id, TaskStatus.RUNNING)
                await emit(
                    execution_id,
                    "task.started",
                    f"Started {node.name}",
                    {"node_id": node.id, "type": node.node_type},
                )
                last_error: BaseException | None = None
                max_retries = max(node.max_retries, 0)
                for attempt in range(max_retries + 1):
                    if cancel_ev.is_set():
                        _transition(node.id, TaskStatus.CANCELLED)
                        raise CancellationError(f"Execution '{execution_id}' cancelled before attempt {attempt+1}")
                    try:
                        with self.telemetry.span(
                            "aco.task.execute", trace_id=execution_id, node_id=node.id, attempt=attempt + 1
                        ):
                            if node.node_type == "tool":
                                if not node.tool_name:
                                    raise ExecutionError(f"Tool node '{node.id}' missing tool_name")
                                perms = set(node.metadata.get("permissions", ["tool:execute", "network:http"]))
                                tool_out = await asyncio.wait_for(
                                    tools.invoke(
                                        node.tool_name,
                                        node.tool_arguments,
                                        perms,
                                        approved=(node.id in approved_set),
                                    ),
                                    timeout=node.timeout_seconds,
                                )
                                res = AgentResult(
                                    agent_id=f"tool:{node.tool_name}",
                                    agent_name=node.name,
                                    output=str(tool_out),
                                    tool_calls=1,
                                    attempts=attempt + 1,
                                )
                            elif node.node_type == "orchestrator":
                                if not orchestrator_runner or not node.orchestrator_id:
                                    raise ExecutionError(f"Orchestrator node '{node.id}' has no runner or orchestrator_id")
                                orch_output = await asyncio.wait_for(
                                    orchestrator_runner(node.orchestrator_id, node.description, full_context),
                                    timeout=node.timeout_seconds,
                                )
                                res = AgentResult(
                                    agent_id=f"orchestrator:{node.orchestrator_id}",
                                    agent_name=node.name,
                                    output=orch_output,
                                    attempts=attempt + 1,
                                )
                            else:
                                if node.agent_id not in agents:
                                    raise ExecutionError(f"No agent registered for node '{node.id}' ({node.agent_id})")
                                agent = agents[node.agent_id]
                                res = await asyncio.wait_for(
                                    agent.run(
                                        node.description,
                                        providers=providers,
                                        tools=tools,
                                        context=full_context,
                                        permissions=set(agent.config.permissions),
                                        output_schema=node.output_schema,
                                        cancel_event=cancel_ev,
                                    ),
                                    timeout=min(node.timeout_seconds, agent.config.timeout_seconds),
                                )
                                res.attempts = attempt + 1
                        if node.idempotency_key:
                            executed_idempotency.add(node.idempotency_key)
                        _transition(node.id, TaskStatus.COMPLETED)
                        self.telemetry.increment("aco_tasks_completed_total", node_type=node.node_type)
                        await emit(
                            execution_id,
                            "task.completed",
                            f"Completed {node.name}",
                            {"node_id": node.id, "attempts": attempt + 1},
                        )
                        return node.id, res, "completed"
                    except ApprovalRequiredError:
                        raise
                    except CancellationError:
                        if task_states[node.id] not in {TaskStatus.CANCELLED, TaskStatus.FAILED}:
                            _transition(node.id, TaskStatus.CANCELLED)
                        raise
                    except Exception as exc:
                        last_error = exc
                        self.telemetry.increment("aco_task_errors_total", category=self.recovery.classify_failure(exc).value)
                        if self.recovery.should_retry(exc, attempt=attempt, max_retries=max_retries):
                            _transition(node.id, TaskStatus.RETRYING)
                            await emit(
                                execution_id,
                                "task.retrying",
                                f"Retrying {node.name} after {type(exc).__name__}",
                                {"node_id": node.id, "attempt": attempt + 1},
                            )
                            await asyncio.sleep(self.recovery.backoff_seconds(attempt))
                            _transition(node.id, TaskStatus.RUNNING)
                            continue
                        break

                assert last_error is not None
                _transition(node.id, TaskStatus.FAILED)
                category = self.recovery.classify_failure(last_error)
                self.dead_letters.append(DeadLetterEntry(
                    execution_id=execution_id,
                    node_id=node.id,
                    node_name=node.name,
                    error=f"{type(last_error).__name__}: {last_error}",
                    category=category.value,
                    attempts=max_retries + 1,
                ))
                await emit(
                    execution_id,
                    "task.failed",
                    f"Failed {node.name}",
                    {"node_id": node.id, "error": str(last_error)[:500], "category": category.value},
                )
                raise last_error

        # Non-blocking frontier scheduler loop
        dag_node_ids = set(dag.nodes.keys())
        terminal_nodes: set[str] = (completed_nodes | skipped_nodes | failed_nodes) & dag_node_ids
        in_flight: dict[asyncio.Task[tuple[str, AgentResult | None, str]], TaskNode] = {}
        scheduled_ids: set[str] = set(terminal_nodes)
        step_counter = len(checkpoints)
        failure_errors: list[tuple[str, BaseException]] = []

        def _ready_frontier() -> list[TaskNode]:
            ready: list[TaskNode] = []
            for nid, node in dag.nodes.items():
                if nid in scheduled_ids or nid in terminal_nodes:
                    continue
                if all((dep in terminal_nodes or dep in completed_nodes or dep in skipped_nodes) for dep in node.depends_on):
                    ready.append(node)
            ready.sort(key=lambda n: n.priority, reverse=True)
            return ready

        while len(terminal_nodes) < len(dag.nodes):
            if cancel_ev.is_set():
                for t in in_flight:
                    t.cancel()
                if in_flight:
                    await asyncio.gather(*in_flight.keys(), return_exceptions=True)
                raise CancellationError(f"Execution '{execution_id}' cancelled")

            for node in _ready_frontier():
                scheduled_ids.add(node.id)
                t = asyncio.create_task(_execute_node(node))
                in_flight[t] = node

            if not in_flight:
                break

            done, _ = await asyncio.wait(in_flight.keys(), return_when=asyncio.FIRST_COMPLETED)
            approval_exc: ApprovalRequiredError | None = None
            fatal_exc: BaseException | None = None

            for finished_task in done:
                node = in_flight.pop(finished_task)
                try:
                    node_id, agent_result, state = finished_task.result()
                    if state == "skipped":
                        skipped_nodes.add(node_id)
                    else:
                        completed_nodes.add(node_id)
                        if agent_result is not None:
                            results[node_id] = agent_result
                    terminal_nodes.add(node_id)
                except ApprovalRequiredError as exc:
                    approval_exc = exc
                    terminal_nodes.add(node.id)
                except CancellationError:
                    for t in in_flight:
                        t.cancel()
                    if in_flight:
                        await asyncio.gather(*in_flight.keys(), return_exceptions=True)
                    raise
                except BaseException as exc:
                    failed_nodes.add(node.id)
                    terminal_nodes.add(node.id)
                    failure_errors.append((node.id, exc))
                    has_recovery_edge = node.id in on_failure_sources
                    if workflow.failure_policy == "fail_fast" and not has_recovery_edge:
                        fatal_exc = exc

            step_counter += 1
            cp = await self.recovery.save_checkpoint(
                execution_id=execution_id,
                step_index=step_counter,
                completed_nodes=sorted(completed_nodes),
                skipped_nodes=sorted(skipped_nodes),
                failed_nodes=sorted(failed_nodes),
                node_outputs=results,
                pending_approval_node=approval_exc.node_id if approval_exc else None,
                metadata={"task_states": {k: v.value for k, v in task_states.items()}},
            )
            checkpoints.append(cp)

            if approval_exc is not None:
                for t in in_flight:
                    t.cancel()
                if in_flight:
                    await asyncio.gather(*in_flight.keys(), return_exceptions=True)
                return ExecutionResult(
                    execution_id=execution_id,
                    status=ExecutionStatus.WAITING_APPROVAL,
                    strategy="workflow",
                    node_results=results,
                    checkpoints=checkpoints,
                    error=str(approval_exc),
                    started_at=started,
                    finished_at=datetime.now(timezone.utc),
                )

            if fatal_exc is not None:
                for t in in_flight:
                    t.cancel()
                if in_flight:
                    await asyncio.gather(*in_flight.keys(), return_exceptions=True)
                raise fatal_exc

        unhandled_failures = [
            (nid, err) for nid, err in failure_errors if nid not in on_failure_sources
        ]
        workflow_results = {nid: results[nid] for nid in dag.nodes if nid in results}
        total_in = sum(r.input_tokens or 0 for r in workflow_results.values())
        total_out = sum(r.output_tokens or 0 for r in workflow_results.values())
        total_cost = round(sum(r.estimated_cost_usd or 0.0 for r in workflow_results.values()), 8)

        if unhandled_failures and workflow.failure_policy == "continue_partial":
            first_nid, first_err = unhandled_failures[0]
            return ExecutionResult(
                execution_id=execution_id,
                status=ExecutionStatus.FAILED,
                strategy="workflow",
                node_results=workflow_results,
                checkpoints=checkpoints,
                error=f"Partial execution failed on '{first_nid}': {type(first_err).__name__}: {first_err}",
                failure_category=self.recovery.classify_failure(first_err),
                started_at=started,
                finished_at=datetime.now(timezone.utc),
                usage={
                    "input_tokens": total_in,
                    "output_tokens": total_out,
                    "estimated_cost_usd": total_cost,
                },
            )

        return ExecutionResult(
            execution_id=execution_id,
            status=ExecutionStatus.COMPLETED,
            strategy="workflow",
            node_results=workflow_results,
            checkpoints=checkpoints,
            started_at=started,
            finished_at=datetime.now(timezone.utc),
            usage={
                "input_tokens": total_in,
                "output_tokens": total_out,
                "estimated_cost_usd": total_cost,
            },
        )
