from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from aco.agents import Agent
from aco.models import Policy

Strategy = Literal[
    "sequential",
    "parallel",
    "adaptive",
    "hierarchical",
    "supervisor",
    "collaborative",
    "event_driven",
    "reviewer_loop",
]

SUPPORTED_STRATEGIES = (
    "sequential",
    "parallel",
    "adaptive",
    "hierarchical",
    "supervisor",
    "collaborative",
    "event_driven",
    "reviewer_loop",
)


@dataclass
class Orchestrator:
    name: str
    agents: list[Agent]
    strategy: Strategy = "adaptive"
    max_concurrency: int = 4
    adaptive: bool = True
    delegation_enabled: bool = True
    failure_policy: Literal["fail_fast", "continue_partial", "replan", "escalate"] = "fail_fast"
    policy: Policy = field(default_factory=Policy)
    children: list["Orchestrator"] = field(default_factory=list)
    orchestrator_id: str | None = None

    def __post_init__(self) -> None:
        if not self.agents and not self.children:
            raise ValueError("An orchestrator requires at least one agent or child orchestrator")
        if self.max_concurrency < 1:
            raise ValueError("max_concurrency must be at least 1")
        if self.strategy not in SUPPORTED_STRATEGIES:
            raise ValueError(f"Unsupported strategy: {self.strategy}")

    def select_strategy(self, task: str) -> str:
        if self.strategy != "adaptive" or not self.adaptive:
            return self.strategy
        lower = task.lower()
        participant_count = len(self.agents) + len(self.children)
        complexity = min(1.0, (len(task) / 1600) + (participant_count / 12))
        if self.children:
            return "hierarchical"
        if participant_count >= 2 and any(k in lower for k in ("review", "audit", "verify", "security")):
            return "reviewer_loop"
        if participant_count >= 3 and complexity >= 0.55:
            return "supervisor"
        return "parallel" if participant_count > 1 and complexity >= 0.45 else "sequential"
