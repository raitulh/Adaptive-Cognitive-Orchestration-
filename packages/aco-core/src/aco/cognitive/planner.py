from __future__ import annotations

import json
import re
from collections.abc import Sequence
from typing import Any, Literal

from aco.models import ExecutionPlan, LLMMessage, Policy, TaskFeatures

_INTENT_KEYWORDS: dict[str, tuple[str, ...]] = {
    "research": ("research", "investigate", "compare", "survey", "summarize", "find", "literature", "analyze"),
    "engineering": ("build", "implement", "code", "refactor", "debug", "test", "api", "schema", "deploy", "architecture"),
    "data_analysis": ("calculate", "metrics", "chart", "dataset", "evaluate", "benchmark", "statistics", "forecast"),
    "tool_automation": ("fetch", "http", "json", "file", "search", "query", "tool", "automate"),
    "review": ("review", "audit", "verify", "validate", "security", "check", "inspect"),
}

_HIGH_RISK_RE = re.compile(
    r"\b(?:delete|drop\s+table|production\s+deploy|transfer\s+funds|external\s+webhook)\b",
    re.IGNORECASE,
)
_DEPENDENCY_MARKERS = ("then", "after", "depends", "before", "followed by", "once complete")


class CognitiveCore:
    """Task understanding, 12-feature analysis, intent classification, and validated planning."""

    @staticmethod
    def normalize_task(task: str) -> str:
        core_task = task.split("\n\nRelevant prior ACO memory:", 1)[0]
        return re.sub(r"\s+", " ", core_task.strip())

    @staticmethod
    def classify_intent(task: str) -> str:
        lower = task.lower()
        scores: dict[str, int] = {}
        for intent, keywords in _INTENT_KEYWORDS.items():
            hits = sum(1 for kw in keywords if kw in lower)
            if hits:
                scores[intent] = hits
        if not scores:
            return "general"
        return max(scores.items(), key=lambda item: item[1])[0]

    @staticmethod
    def estimate_complexity(task: str, *, agent_count: int = 1, tool_count: int = 0) -> float:
        normalized = CognitiveCore.normalize_task(task)
        clauses = len(re.split(r"[.;\n]| and | then | after ", normalized.lower()))
        length_score = min(0.45, len(normalized) / 1400.0)
        clause_score = min(0.30, max(0, clauses - 1) * 0.08)
        team_score = min(0.20, max(0, agent_count - 1) * 0.06)
        tool_score = min(0.15, tool_count * 0.03)
        return round(min(1.0, 0.1 + length_score + clause_score + team_score + tool_score), 4)

    @staticmethod
    def decompose_subtasks(task: str, *, max_steps: int = 8) -> list[str]:
        parts = [p.strip(" -*\t") for p in re.split(r"(?:\n+|\s+then\s+|;\s*)", task.strip()) if p.strip()]
        if len(parts) <= 1:
            return [CognitiveCore.normalize_task(task)]
        return parts[:max_steps]

    def analyze_task(
        self,
        task: str,
        *,
        agents: Sequence[Any],
        policy: Policy | None = None,
        historical_similarity: float = 0.0,
    ) -> TaskFeatures:
        normalized = self.normalize_task(task)
        lower = normalized.lower()
        subtasks = self.decompose_subtasks(normalized)
        tool_reqs = sorted({
            tool_name
            for a in agents
            for tool_name in getattr(getattr(a, "config", None), "allowed_tools", [])
        })
        capabilities = sorted({
            str(getattr(getattr(a, "config", None), "role", "assistant"))
            for a in agents
        })
        complexity = self.estimate_complexity(normalized, agent_count=len(agents), tool_count=len(tool_reqs))
        dep_hits = sum(1 for m in _DEPENDENCY_MARKERS if m in lower)
        dep_density = round(min(1.0, (dep_hits * 0.25) + (0.2 if len(subtasks) > 1 else 0.0)), 4)
        parallel_potential = round(
            max(0.0, min(1.0, (len(agents) / 6.0) * (1.0 - 0.5 * dep_density))),
            4,
        )
        high_risk = bool(_HIGH_RISK_RE.search(normalized))
        sensitivity: Literal["low", "medium", "high"] = (
            "high" if high_risk else ("medium" if tool_reqs else "low")
        )
        expected_duration_ms = round(500.0 + (complexity * 4500.0) + (len(subtasks) * 350.0), 1)
        return TaskFeatures(
            complexity=complexity,
            subtask_count=len(subtasks),
            dependency_density=dep_density,
            expected_duration_ms=expected_duration_ms,
            required_capabilities=capabilities,
            tool_requirements=tool_reqs,
            parallelization_potential=parallel_potential,
            reliability_target=0.95 if high_risk else 0.9,
            latency_target_ms=(policy.timeout_seconds * 1000.0) if policy else 30000.0,
            cost_budget_usd=policy.budget_max_cost_usd if policy else None,
            security_sensitivity=sensitivity,
            historical_similarity=max(0.0, min(1.0, historical_similarity)),
        )

    def plan(
        self,
        task: str,
        *,
        agents: Sequence[Any],
        orchestrator_strategy: str = "adaptive",
        has_children: bool = False,
        policy: Policy | None = None,
        historical_similarity: float = 0.0,
    ) -> ExecutionPlan:
        normalized = self.normalize_task(task)
        intent = self.classify_intent(normalized)
        features = self.analyze_task(
            normalized, agents=agents, policy=policy, historical_similarity=historical_similarity
        )
        subtasks = self.decompose_subtasks(normalized)
        allowed = set(policy.allowed_strategies) if policy else {
            "sequential",
            "parallel",
            "supervisor",
            "collaborative",
            "hierarchical",
            "event_driven",
            "reviewer_loop",
        }
        requires_approval = bool(
            policy
            and policy.require_human_approval_for_high_risk
            and features.security_sensitivity == "high"
        )

        if orchestrator_strategy != "adaptive":
            selected = orchestrator_strategy
            rationale = f"Explicitly configured strategy '{orchestrator_strategy}'."
        elif has_children and "hierarchical" in allowed:
            selected = "hierarchical"
            rationale = "Child orchestrators are registered; hierarchical delegation preserves team boundaries."
        elif intent == "review" and len(agents) >= 2 and "reviewer_loop" in allowed:
            selected = "reviewer_loop"
            rationale = "Review intent with multiple agents favors iterative generator-reviewer validation."
        elif len(agents) >= 3 and features.complexity >= 0.55 and "supervisor" in allowed:
            selected = "supervisor"
            rationale = f"High complexity ({features.complexity:.2f}) with {len(agents)} agents favors supervisor synthesis."
        elif len(agents) > 1 and features.parallelization_potential >= 0.35 and (len(subtasks) > 1 or features.complexity >= 0.45) and "parallel" in allowed:
            selected = "parallel"
            rationale = f"Parallelization potential ({features.parallelization_potential:.2f}) favors concurrent fan-out."
        elif "sequential" in allowed:
            selected = "sequential"
            rationale = f"Dependency density ({features.dependency_density:.2f}) favors deterministic sequential pipeline."
        else:
            selected = policy.fallback_strategy if policy else "sequential"
            rationale = "Fallback to configured policy baseline."

        return ExecutionPlan(
            task=task,
            normalized_task=normalized,
            intent=intent,
            complexity=features.complexity,
            selected_strategy=selected,
            rationale=rationale,
            subtasks=subtasks,
            estimated_steps=max(len(agents), len(subtasks), 1),
            requires_approval=requires_approval,
            features=features,
        )

    async def plan_with_provider(
        self,
        task: str,
        *,
        agents: Sequence[Any],
        provider: Any = None,
        model: str = "mock-model",
        orchestrator_strategy: str = "adaptive",
        has_children: bool = False,
        policy: Policy | None = None,
        historical_similarity: float = 0.0,
    ) -> ExecutionPlan:
        """LLM-assisted structured planning with deterministic heuristic fallback."""
        base_plan = self.plan(
            task,
            agents=agents,
            orchestrator_strategy=orchestrator_strategy,
            has_children=has_children,
            policy=policy,
            historical_similarity=historical_similarity,
        )
        if provider is None:
            return base_plan

        allowed = list(policy.allowed_strategies) if policy else [
            "sequential",
            "parallel",
            "supervisor",
            "collaborative",
            "hierarchical",
            "event_driven",
            "reviewer_loop",
        ]
        prompt = (
            "Return strict JSON with keys 'intent', 'subtasks' (array of strings), "
            f"'recommended_strategy' (one of {allowed}), and 'rationale'. Task: {base_plan.normalized_task}"
        )
        try:
            resp = await provider.generate(
                model=model,
                messages=[
                    LLMMessage(role="system", content="You are the ACO Cognitive Planner. Output valid JSON only."),
                    LLMMessage(role="user", content=prompt),
                ],
                temperature=0.1,
            )
            parsed = json.loads((resp.content or "").strip())
            if not isinstance(parsed, dict):
                return base_plan
            subtasks = [str(s).strip() for s in parsed.get("subtasks", []) if str(s).strip()][:8]
            strat = str(parsed.get("recommended_strategy", "")).strip()
            selected = (
                base_plan.selected_strategy
                if orchestrator_strategy != "adaptive"
                else (strat if strat in allowed else base_plan.selected_strategy)
            )
            return base_plan.model_copy(update={
                "intent": str(parsed.get("intent") or base_plan.intent),
                "selected_strategy": selected,
                "subtasks": subtasks or base_plan.subtasks,
                "rationale": str(parsed.get("rationale") or base_plan.rationale),
                "estimated_steps": max(len(agents), len(subtasks or base_plan.subtasks), 1),
            })
        except Exception:
            return base_plan
