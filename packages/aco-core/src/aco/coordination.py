from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

from aco.models import TaskNode, Workflow
from aco.orchestrators import Orchestrator

ConflictResolutionMode = Literal["priority", "evidence", "supervisor_arbitration", "human_approval"]


@dataclass
class AgentOutputCandidate:
    agent_id: str
    agent_name: str
    output: str
    priority: int = 0
    confidence: float = 0.5
    evidence_count: int = 0


@dataclass
class ConflictResolutionResult:
    winner_agent_id: str
    winner_output: str
    mode: ConflictResolutionMode
    rationale: str
    requires_human_approval: bool = False
    recorded_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class ConflictResolver:
    """Resolves disagreements between peer agents or orchestrators deterministically."""

    @staticmethod
    def resolve(
        candidates: list[AgentOutputCandidate],
        *,
        mode: ConflictResolutionMode = "evidence",
        supervisor_agent_id: str | None = None,
    ) -> ConflictResolutionResult:
        if not candidates:
            raise ValueError("ConflictResolver requires at least one candidate output")
        if len(candidates) == 1:
            only = candidates[0]
            return ConflictResolutionResult(
                winner_agent_id=only.agent_id,
                winner_output=only.output,
                mode=mode,
                rationale="Single candidate output; no conflict.",
            )

        if mode == "priority":
            winner = max(candidates, key=lambda c: (c.priority, c.confidence, len(c.output)))
            rationale = f"Selected '{winner.agent_name}' by highest priority ({winner.priority})."
        elif mode == "supervisor_arbitration" and supervisor_agent_id:
            sup = next((c for c in candidates if c.agent_id == supervisor_agent_id), None)
            winner = sup or max(candidates, key=lambda c: (c.confidence, c.evidence_count))
            rationale = f"Supervisor arbitration selected '{winner.agent_name}'."
        elif mode == "human_approval":
            winner = max(candidates, key=lambda c: (c.confidence, c.priority))
            return ConflictResolutionResult(
                winner_agent_id=winner.agent_id,
                winner_output=winner.output,
                mode=mode,
                rationale="Escalated conflicting outputs for explicit human approval.",
                requires_human_approval=True,
            )
        else:
            winner = max(
                candidates,
                key=lambda c: (c.evidence_count, c.confidence, c.priority, len(c.output)),
            )
            rationale = (
                f"Evidence scoring selected '{winner.agent_name}' "
                f"(evidence={winner.evidence_count}, confidence={winner.confidence:.2f})."
            )

        return ConflictResolutionResult(
            winner_agent_id=winner.agent_id,
            winner_output=winner.output,
            mode=mode,
            rationale=rationale,
        )


@dataclass
class CoordinationEventRecord:
    id: str = field(default_factory=lambda: uuid4().hex)
    execution_id: str = ""
    source_orchestrator_id: str | None = None
    target_orchestrator_id: str | None = None
    event_type: str = "coordination.step"
    detail: dict[str, object] = field(default_factory=dict)
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class CoordinationEngine:
    """Translates coordination patterns into validated executable task DAGs."""

    @staticmethod
    def build_workflow(
        task: str,
        *,
        orchestrator: Orchestrator,
        strategy: str,
        execution_id: str,
        require_approval: bool = False,
    ) -> Workflow:
        orch_key = orchestrator.orchestrator_id or orchestrator.name
        agents = orchestrator.agents
        nodes: list[TaskNode] = []

        if not agents:
            raise ValueError("Cannot build agent workflow with empty agent list")

        clean_strategy = strategy.removeprefix("hierarchical-")

        if clean_strategy == "supervisor" and len(agents) >= 2:
            supervisor = agents[0]
            workers = agents[1:]
            plan_id = f"{execution_id}:{orch_key}:plan"
            nodes.append(TaskNode(
                id=plan_id,
                name=f"{supervisor.config.name}-plan",
                description=f"As supervisor, decompose and assign work for the objective:\n{task}",
                agent_id=supervisor.config.id,
                depends_on=[],
                priority=10,
                timeout_seconds=supervisor.config.timeout_seconds,
                max_retries=supervisor.config.max_retries,
            ))
            worker_ids: list[str] = []
            for idx, worker in enumerate(workers):
                wid = f"{execution_id}:{orch_key}:worker-{idx}"
                worker_ids.append(wid)
                nodes.append(TaskNode(
                    id=wid,
                    name=f"{worker.config.name}-{idx+1}",
                    description=f"Execute your specialized portion of the supervisor plan for:\n{task}",
                    agent_id=worker.config.id,
                    depends_on=[plan_id],
                    priority=5,
                    timeout_seconds=worker.config.timeout_seconds,
                    max_retries=worker.config.max_retries,
                ))
            synth_id = f"{execution_id}:{orch_key}:synthesize"
            nodes.append(TaskNode(
                id=synth_id,
                name=f"{supervisor.config.name}-synthesize",
                description=f"Synthesize all worker outputs into a coherent final answer for:\n{task}",
                agent_id=supervisor.config.id,
                depends_on=worker_ids,
                priority=1,
                timeout_seconds=supervisor.config.timeout_seconds,
                max_retries=supervisor.config.max_retries,
            ))

        elif clean_strategy == "collaborative" and len(agents) >= 2:
            worker_ids = []
            for idx, agent in enumerate(agents):
                nid = f"{execution_id}:{orch_key}:collab-{idx}"
                worker_ids.append(nid)
                nodes.append(TaskNode(
                    id=nid,
                    name=f"{agent.config.name}-{idx+1}",
                    description=f"Contribute independent perspective as {agent.config.role} for:\n{task}",
                    agent_id=agent.config.id,
                    depends_on=[],
                    priority=5,
                    timeout_seconds=agent.config.timeout_seconds,
                    max_retries=agent.config.max_retries,
                ))
            lead = agents[0]
            nodes.append(TaskNode(
                id=f"{execution_id}:{orch_key}:consensus",
                name=f"{lead.config.name}-consensus",
                description=f"Merge and resolve differences across peer perspectives for:\n{task}",
                agent_id=lead.config.id,
                depends_on=worker_ids,
                priority=1,
                timeout_seconds=lead.config.timeout_seconds,
                max_retries=lead.config.max_retries,
            ))

        elif clean_strategy == "reviewer_loop" and len(agents) >= 2:
            generator = agents[0]
            reviewer = agents[1]
            draft_id = f"{execution_id}:{orch_key}:draft"
            review_id = f"{execution_id}:{orch_key}:review"
            finalize_id = f"{execution_id}:{orch_key}:finalize"
            nodes.append(TaskNode(
                id=draft_id,
                name=f"{generator.config.name}-draft",
                description=f"Produce initial high-rigor solution for:\n{task}",
                agent_id=generator.config.id,
                depends_on=[],
                priority=10,
                timeout_seconds=generator.config.timeout_seconds,
                max_retries=generator.config.max_retries,
            ))
            nodes.append(TaskNode(
                id=review_id,
                name=f"{reviewer.config.name}-review",
                description=f"Audit correctness, edge cases, constraints, and clarity of the draft for:\n{task}",
                agent_id=reviewer.config.id,
                depends_on=[draft_id],
                priority=5,
                timeout_seconds=reviewer.config.timeout_seconds,
                max_retries=reviewer.config.max_retries,
            ))
            nodes.append(TaskNode(
                id=finalize_id,
                name=f"{generator.config.name}-finalize",
                description=f"Address reviewer feedback and deliver the verified solution for:\n{task}",
                agent_id=generator.config.id,
                depends_on=[review_id],
                priority=1,
                timeout_seconds=generator.config.timeout_seconds,
                max_retries=generator.config.max_retries,
            ))

        elif clean_strategy == "parallel":
            for idx, agent in enumerate(agents):
                nodes.append(TaskNode(
                    id=f"{execution_id}:{orch_key}:{idx}",
                    name=f"{agent.config.name}-{idx+1}",
                    description=task,
                    agent_id=agent.config.id,
                    depends_on=[],
                    priority=len(agents) - idx,
                    timeout_seconds=agent.config.timeout_seconds,
                    max_retries=agent.config.max_retries,
                ))

        else:
            previous_id: str | None = None
            for idx, agent in enumerate(agents):
                deps = [previous_id] if previous_id else []
                desc = (
                    task
                    if idx == 0
                    else f"Continue and refine the preceding result for the original task:\n{task}"
                )
                nid = f"{execution_id}:{orch_key}:{idx}"
                nodes.append(TaskNode(
                    id=nid,
                    name=f"{agent.config.name}-{idx+1}",
                    description=desc,
                    agent_id=agent.config.id,
                    depends_on=deps,
                    priority=len(agents) - idx,
                    timeout_seconds=agent.config.timeout_seconds,
                    max_retries=agent.config.max_retries,
                ))
                previous_id = nid

        if require_approval and nodes:
            gate_id = f"{execution_id}:{orch_key}:approval"
            first = nodes[0]
            gate = TaskNode(
                id=gate_id,
                name="human-approval-gate",
                description=f"Approve high-risk execution plan for: {task[:200]}",
                node_type="human_approval",
                depends_on=[],
                priority=100,
            )
            first.depends_on.append(gate_id)
            nodes.insert(0, gate)

        return Workflow(
            name=f"{orchestrator.name}-execution",
            nodes=nodes,
            max_concurrency=orchestrator.max_concurrency,
            failure_policy=orchestrator.failure_policy,
            policy=orchestrator.policy,
        )
