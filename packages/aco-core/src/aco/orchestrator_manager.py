from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal
from uuid import uuid4

from aco.agents import Agent
from aco.errors import ConfigurationError
from aco.models import OrchestratorConfig, Policy
from aco.orchestrators import Orchestrator

LifecycleState = Literal["active", "suspended", "terminated"]


@dataclass
class ManagedOrchestrator:
    id: str
    orchestrator: Orchestrator
    parent_id: str | None = None
    state: LifecycleState = "active"
    policy: Policy = field(default_factory=Policy)


@dataclass
class OrchestratorManager:
    """Bounded registry & lifecycle manager for validated orchestrator topologies."""

    max_orchestrators: int = 64
    max_depth: int = 4
    _items: dict[str, Orchestrator] = field(default_factory=dict)
    _parents: dict[str, str | None] = field(default_factory=dict)
    _states: dict[str, LifecycleState] = field(default_factory=dict)
    _policies: dict[str, Policy] = field(default_factory=dict)

    def create_from_spec(
        self,
        spec: OrchestratorConfig,
        *,
        agent_lookup: dict[str, Agent],
        parent_id: str | None = None,
        policy: Policy | None = None,
    ) -> str:
        agents = []
        for aid in spec.agent_ids:
            if aid not in agent_lookup:
                raise ConfigurationError(f"Unknown agent '{aid}' in orchestrator spec '{spec.name}'")
            agents.append(agent_lookup[aid])
        orch = Orchestrator(
            name=spec.name,
            agents=agents,
            strategy=spec.strategy,  # type: ignore[arg-type]
            max_concurrency=spec.max_concurrency,
            adaptive=spec.adaptive,
            delegation_enabled=spec.delegation_enabled,
            failure_policy=spec.failure_policy,
            policy=policy or Policy(),
            orchestrator_id=spec.id,
        )
        return self.register(orch, parent_id=parent_id, policy=policy)

    def register(
        self,
        orchestrator: Orchestrator,
        *,
        parent_id: str | None = None,
        policy: Policy | None = None,
    ) -> str:
        active_count = sum(1 for st in self._states.values() if st != "terminated")
        if active_count >= self.max_orchestrators:
            raise ConfigurationError("Maximum orchestrator count reached")
        parent_depth = self.depth(parent_id) if parent_id else 0
        if parent_depth + 1 > self.max_depth:
            raise ConfigurationError("Maximum orchestrator hierarchy depth exceeded")
        if parent_id and parent_id not in self._items:
            raise ConfigurationError(f"Unknown parent orchestrator: {parent_id}")
        if parent_id and self._states.get(parent_id) == "terminated":
            raise ConfigurationError(f"Parent orchestrator '{parent_id}' is terminated")
        identifier = orchestrator.orchestrator_id or str(uuid4())
        if identifier in self._items:
            raise ConfigurationError(f"Orchestrator already registered: {identifier}")
        orchestrator.orchestrator_id = identifier
        self._items[identifier] = orchestrator
        self._parents[identifier] = parent_id
        self._states[identifier] = "active"
        self._policies[identifier] = policy or orchestrator.policy
        if parent_id:
            self._items[parent_id].children.append(orchestrator)
        return identifier

    def get(self, orchestrator_id: str) -> Orchestrator:
        try:
            return self._items[orchestrator_id]
        except KeyError as exc:
            raise ConfigurationError(f"Unknown orchestrator: {orchestrator_id}") from exc

    def state_of(self, orchestrator_id: str) -> LifecycleState:
        self.get(orchestrator_id)
        return self._states[orchestrator_id]

    def suspend(self, orchestrator_id: str) -> None:
        self.get(orchestrator_id)
        if self._states[orchestrator_id] == "terminated":
            raise ConfigurationError("Cannot suspend a terminated orchestrator")
        self._states[orchestrator_id] = "suspended"

    def resume(self, orchestrator_id: str) -> None:
        self.get(orchestrator_id)
        if self._states[orchestrator_id] == "terminated":
            raise ConfigurationError("Cannot resume a terminated orchestrator")
        self._states[orchestrator_id] = "active"

    def terminate(self, orchestrator_id: str) -> None:
        orch = self.get(orchestrator_id)
        self._states[orchestrator_id] = "terminated"
        parent_id = self._parents.get(orchestrator_id)
        if parent_id and parent_id in self._items:
            self._items[parent_id].children = [
                c for c in self._items[parent_id].children if c.orchestrator_id != orchestrator_id
            ]
        for child in list(orch.children):
            if child.orchestrator_id and child.orchestrator_id in self._items:
                self.terminate(child.orchestrator_id)

    def depth(self, orchestrator_id: str | None) -> int:
        depth = 0
        current = orchestrator_id
        while current:
            depth += 1
            current = self._parents.get(current)
            if depth > self.max_depth:
                raise ConfigurationError("Orchestrator hierarchy contains a cycle or exceeds its depth limit")
        return depth

    def attach_child(self, parent_id: str, child_id: str) -> None:
        parent = self.get(parent_id)
        child = self.get(child_id)
        if self._parents.get(child_id) is not None:
            raise ConfigurationError("Child orchestrator already has a parent")
        cursor: str | None = parent_id
        while cursor:
            if cursor == child_id:
                raise ConfigurationError("Attaching this child would create an orchestrator cycle")
            cursor = self._parents.get(cursor)
        if parent_id == child_id or self.depth(parent_id) + 1 > self.max_depth:
            raise ConfigurationError("Invalid orchestrator hierarchy")
        parent.children.append(child)
        self._parents[child_id] = parent_id

    def list_managed(self) -> list[ManagedOrchestrator]:
        return [
            ManagedOrchestrator(
                id=oid,
                orchestrator=orch,
                parent_id=self._parents.get(oid),
                state=self._states[oid],
                policy=self._policies[oid],
            )
            for oid, orch in self._items.items()
        ]
