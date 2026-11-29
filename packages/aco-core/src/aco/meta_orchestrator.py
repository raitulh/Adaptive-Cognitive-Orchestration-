from __future__ import annotations

from dataclasses import dataclass, field

from aco.cognitive.planner import CognitiveCore
from aco.coordination import ConflictResolver, CoordinationEngine
from aco.learning.bandit import ContextualStrategyBandit, StrategyRegistry
from aco.models import ExecutionPlan, Policy
from aco.orchestrator_manager import OrchestratorManager
from aco.orchestrators import Orchestrator


@dataclass
class MetaOrchestrator:
    """Top-level coordinator analyzing tasks, resolving conflicts, and delegating sub-orchestrators."""

    cognitive: CognitiveCore = field(default_factory=CognitiveCore)
    manager: OrchestratorManager = field(default_factory=OrchestratorManager)
    coordinator: CoordinationEngine = field(default_factory=CoordinationEngine)
    bandit: ContextualStrategyBandit = field(default_factory=ContextualStrategyBandit)
    strategies: StrategyRegistry = field(default_factory=StrategyRegistry)
    conflict_resolver: ConflictResolver = field(default_factory=ConflictResolver)

    def analyze_and_select(
        self,
        task: str,
        *,
        orchestrator: Orchestrator,
        adaptive: bool = True,
        policy: Policy | None = None,
    ) -> tuple[ExecutionPlan, list[float]]:
        active_policy = policy or orchestrator.policy
        plan = self.cognitive.plan(
            task,
            agents=orchestrator.agents,
            orchestrator_strategy=orchestrator.strategy,
            has_children=bool(orchestrator.children),
            policy=active_policy,
        )
        has_tools = any(bool(a.config.allowed_tools) for a in orchestrator.agents)
        features = self.bandit.extract_features(
            task_length=len(plan.normalized_task),
            complexity=plan.complexity,
            agent_count=len(orchestrator.agents),
            has_tools=has_tools,
            has_children=bool(orchestrator.children),
        )
        if adaptive and orchestrator.strategy == "adaptive" and orchestrator.adaptive:
            if not orchestrator.children:
                chosen = self.bandit.choose(
                    features=features,
                    allowed=active_policy.allowed_strategies,
                    preferred=plan.selected_strategy,
                )
                if chosen != plan.selected_strategy:
                    plan.rationale += f" Bandit selected '{chosen}' from contextual performance weights."
                    plan.selected_strategy = chosen
        return plan, features
