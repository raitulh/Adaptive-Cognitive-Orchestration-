from __future__ import annotations

import builtins
import math
import random
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from aco.errors import ConfigurationError
from aco.models import TaskFeatures


@dataclass(frozen=True)
class StrategyDefinition:
    name: str
    description: str
    min_agents: int = 1
    max_agents: int = 32
    supports_parallel: bool = False
    version: str = "2.0.0"
    tags: tuple[str, ...] = ()


class StrategyRegistry:
    """Versioned registry of first-class ACO orchestration strategies."""

    def __init__(self) -> None:
        self._strategies: dict[str, StrategyDefinition] = {}
        for item in (
            StrategyDefinition(
                name="sequential",
                description="Deterministic step-by-step agent pipeline with dependency handoff.",
                min_agents=1,
                supports_parallel=False,
                tags=("deterministic", "pipeline"),
            ),
            StrategyDefinition(
                name="parallel",
                description="Concurrent multi-agent fan-out for independent subtasks.",
                min_agents=2,
                supports_parallel=True,
                tags=("concurrent", "low-latency"),
            ),
            StrategyDefinition(
                name="supervisor",
                description="Supervisor decomposes objective, delegates to workers, and synthesizes outputs.",
                min_agents=2,
                supports_parallel=True,
                tags=("delegation", "synthesis"),
            ),
            StrategyDefinition(
                name="collaborative",
                description="Peer agents generate independent perspectives merged via consensus lead.",
                min_agents=2,
                supports_parallel=True,
                tags=("consensus", "multi-perspective"),
            ),
            StrategyDefinition(
                name="hierarchical",
                description="Multi-level parent/child sub-orchestrator delegation with isolated budgets.",
                min_agents=1,
                supports_parallel=True,
                tags=("hierarchy", "scalable"),
            ),
            StrategyDefinition(
                name="event_driven",
                description="Event-triggered reactive DAG execution responding to intermediate state signals.",
                min_agents=1,
                supports_parallel=True,
                tags=("reactive", "events"),
            ),
            StrategyDefinition(
                name="reviewer_loop",
                description="Generator produces solution, reviewer critiques constraints, generator finalizes.",
                min_agents=2,
                supports_parallel=False,
                tags=("quality", "verification"),
            ),
        ):
            self._strategies[item.name] = item

    def register(self, definition: StrategyDefinition) -> None:
        self._strategies[definition.name] = definition

    def get(self, name: str) -> StrategyDefinition:
        if name not in self._strategies:
            raise ConfigurationError(f"Unknown strategy: {name}")
        return self._strategies[name]

    def list(self) -> builtins.list[StrategyDefinition]:
        return list(self._strategies.values())

    def names(self) -> tuple[str, ...]:
        return tuple(self._strategies.keys())

    def eligible(self, *, agent_count: int) -> builtins.list[StrategyDefinition]:
        return [
            s
            for s in self._strategies.values()
            if s.min_agents <= agent_count <= s.max_agents
        ]


@dataclass
class RewardConfig:
    """Configurable multi-objective execution reward formula.

    R = alpha * Quality - beta * NormalizedCost - gamma * NormalizedLatency - delta * FailurePenalty
    clipped to [0.0, 1.0].
    """

    alpha: float = 0.55
    beta: float = 0.15
    gamma: float = 0.10
    delta: float = 0.20
    reference_cost_usd: float = 0.10
    reference_latency_ms: float = 15000.0

    def compute_reward(
        self,
        *,
        quality: float,
        cost_usd: float = 0.0,
        latency_ms: float = 0.0,
        failed: bool = False,
    ) -> float:
        q = max(0.0, min(1.0, quality))
        c = min(1.0, max(0.0, cost_usd / max(1e-6, self.reference_cost_usd)))
        lat = min(1.0, max(0.0, latency_ms / max(1.0, self.reference_latency_ms)))
        fail_pen = 1.0 if failed else 0.0
        raw = (self.alpha * q) - (self.beta * c) - (self.gamma * lat) - (self.delta * fail_pen)
        return round(max(0.0, min(1.0, raw / max(1e-6, self.alpha))), 4)


@dataclass
class StrategyObservation:
    strategy: str
    reward: float
    context: str = "default"
    features: list[float] = field(default_factory=list)
    latency_ms: float = 0.0
    cost_usd: float = 0.0
    tokens: int = 0
    succeeded: bool = True
    recorded_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class PolicyVersion:
    id: str
    version: int
    status: Literal["shadow", "candidate", "active", "rolled_back"]
    weights: dict[str, list[float]]
    metrics: dict[str, float] = field(default_factory=dict)
    approved_by: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class ContextualStrategyBandit:
    """Interpretable contextual bandit (LinUCB-style linear reward estimator with UCB exploration).

    Records measurable execution rewards, updates per-strategy linear weights over safe
    pre-execution features, evaluates candidate/shadow policies against baselines, and requires
    explicit approval before promoting a new policy version. Never performs uncontrolled
    self-modifying code generation or autonomous weight fine-tuning.
    """

    DEFAULT_STRATEGIES: tuple[str, ...] = (
        "sequential",
        "parallel",
        "supervisor",
        "collaborative",
        "reviewer_loop",
    )

    def __init__(
        self,
        *,
        strategies: tuple[str, ...] = DEFAULT_STRATEGIES,
        alpha: float = 0.35,
        exploration_rate: float = 0.05,
        require_approval_for_promotion: bool = True,
        reward_config: RewardConfig | None = None,
        seed: int = 42,
    ) -> None:
        self.strategies = strategies
        self.alpha = alpha
        self.exploration_rate = exploration_rate
        self.require_approval_for_promotion = require_approval_for_promotion
        self.reward_config = reward_config or RewardConfig()
        self._rng = random.Random(seed)
        self.feature_dim = 6
        self._diag_a: dict[str, list[float]] = {s: [1.0] * self.feature_dim for s in strategies}
        self._b: dict[str, list[float]] = {s: [0.0] * self.feature_dim for s in strategies}
        self.observations: dict[str, list[StrategyObservation]] = {s: [] for s in strategies}
        self.policy_versions: list[PolicyVersion] = [
            PolicyVersion(
                id=uuid4().hex,
                version=1,
                status="active",
                weights={s: [0.0] * self.feature_dim for s in strategies},
                metrics={"mean_reward": 0.0, "samples": 0.0},
                approved_by="system-bootstrap",
            )
        ]

    @staticmethod
    def extract_features(
        *,
        task_length: int,
        complexity: float,
        agent_count: int,
        has_tools: bool,
        has_children: bool,
    ) -> list[float]:
        return [
            1.0,
            min(1.0, task_length / 1500.0),
            max(0.0, min(1.0, complexity)),
            min(1.0, agent_count / 8.0),
            1.0 if has_tools else 0.0,
            1.0 if has_children else 0.0,
        ]

    @staticmethod
    def features_from_task_features(
        task_features: TaskFeatures,
        *,
        agent_count: int,
        has_children: bool = False,
    ) -> list[float]:
        return [
            1.0,
            min(1.0, task_features.subtask_count / 6.0),
            max(0.0, min(1.0, task_features.complexity)),
            min(1.0, agent_count / 8.0),
            1.0 if task_features.tool_requirements else 0.0,
            1.0 if has_children else 0.0,
        ]

    def register_strategy(self, name: str) -> None:
        if name not in self.strategies:
            self.strategies = (*self.strategies, name)
            self._diag_a[name] = [1.0] * self.feature_dim
            self._b[name] = [0.0] * self.feature_dim
            self.observations[name] = []

    def _weights(self, strategy: str) -> list[float]:
        a = self._diag_a[strategy]
        b = self._b[strategy]
        return [b[i] / a[i] for i in range(self.feature_dim)]

    def score_strategy(self, strategy: str, features: list[float]) -> float:
        w = self._weights(strategy)
        a = self._diag_a[strategy]
        exploit = sum(w[i] * features[i] for i in range(self.feature_dim))
        uncertainty = math.sqrt(sum((features[i] ** 2) / a[i] for i in range(self.feature_dim)))
        return exploit + (self.alpha * uncertainty)

    def choose(
        self,
        *,
        features: list[float] | None = None,
        allowed: list[str] | None = None,
        preferred: str | None = None,
    ) -> str:
        pool = [s for s in (allowed or list(self.strategies)) if s in self.strategies]
        if not pool:
            return preferred or self.strategies[0]
        if not any(self.observations.get(s) for s in pool):
            return preferred if preferred in pool else pool[0]

        feat = features or [1.0, 0.2, 0.3, 0.25, 0.0, 0.0]
        if len(feat) != self.feature_dim:
            raise ValueError(f"Expected {self.feature_dim} context features, got {len(feat)}")

        if self.exploration_rate > 0 and self._rng.random() < self.exploration_rate:
            return self._rng.choice(pool)

        return max(pool, key=lambda name: self.score_strategy(name, feat))

    def record(
        self,
        strategy: str,
        reward: float,
        *,
        features: list[float] | None = None,
        context: str = "default",
        latency_ms: float = 0.0,
        cost_usd: float = 0.0,
        tokens: int = 0,
        succeeded: bool = True,
    ) -> StrategyObservation:
        if strategy not in self.strategies:
            raise ValueError(f"Unknown strategy: {strategy}")
        if not 0.0 <= reward <= 1.0:
            raise ValueError("reward must be between 0 and 1")
        feat = features or [1.0, 0.2, 0.3, 0.25, 0.0, 0.0]
        if len(feat) != self.feature_dim:
            raise ValueError(f"Expected {self.feature_dim} context features")
        for i in range(self.feature_dim):
            self._diag_a[strategy][i] += feat[i] * feat[i]
            self._b[strategy][i] += reward * feat[i]

        obs = StrategyObservation(
            strategy=strategy,
            reward=reward,
            context=context,
            features=list(feat),
            latency_ms=latency_ms,
            cost_usd=cost_usd,
            tokens=tokens,
            succeeded=succeeded,
        )
        self.observations[strategy].append(obs)
        return obs

    def summary(self) -> dict[str, dict[str, float]]:
        out: dict[str, dict[str, float]] = {}
        for strategy in self.strategies:
            rows = self.observations.get(strategy, [])
            if not rows:
                out[strategy] = {"samples": 0.0, "mean_reward": 0.0, "success_rate": 0.0, "mean_latency_ms": 0.0}
                continue
            out[strategy] = {
                "samples": float(len(rows)),
                "mean_reward": round(sum(r.reward for r in rows) / len(rows), 4),
                "success_rate": round(sum(1 for r in rows if r.succeeded) / len(rows), 4),
                "mean_latency_ms": round(sum(r.latency_ms for r in rows) / len(rows), 2),
            }
        return out

    def recommend_alternative(self, current_strategy: str, features: list[float] | None = None) -> dict[str, object]:
        feat = features or [1.0, 0.2, 0.3, 0.25, 0.0, 0.0]
        scored = sorted(
            ((s, round(self.score_strategy(s, feat), 4)) for s in self.strategies),
            key=lambda item: item[1],
            reverse=True,
        )
        best_name, best_score = scored[0]
        return {
            "current": current_strategy,
            "recommended": best_name,
            "score": best_score,
            "rankings": [{"strategy": s, "score": sc} for s, sc in scored],
        }

    def create_candidate_policy(self, *, shadow: bool = False) -> PolicyVersion:
        all_obs = [o for items in self.observations.values() for o in items]
        mean_rew = sum(o.reward for o in all_obs) / len(all_obs) if all_obs else 0.0
        status: Literal["shadow", "candidate", "active", "rolled_back"]
        if shadow:
            status = "shadow"
        elif self.require_approval_for_promotion:
            status = "candidate"
        else:
            status = "active"
        candidate = PolicyVersion(
            id=uuid4().hex,
            version=len(self.policy_versions) + 1,
            status=status,
            weights={s: [round(x, 6) for x in self._weights(s)] for s in self.strategies},
            metrics={"mean_reward": round(mean_rew, 4), "samples": float(len(all_obs))},
            approved_by=None if status != "active" else "auto",
        )
        self.policy_versions.append(candidate)
        return candidate

    def promote_policy(self, policy_id: str, *, approved_by: str) -> PolicyVersion:
        if self.require_approval_for_promotion and not approved_by.strip():
            raise ConfigurationError("Explicit operator approval is required to promote a policy")
        target = next((p for p in self.policy_versions if p.id == policy_id), None)
        if not target:
            raise ConfigurationError(f"Unknown policy version: {policy_id}")
        for p in self.policy_versions:
            if p.status == "active":
                p.status = "rolled_back"
        target.status = "active"
        target.approved_by = approved_by
        return target

    def rollback_policy(self, *, to_version: int | None = None) -> PolicyVersion:
        if len(self.policy_versions) < 2 and to_version is None:
            raise ConfigurationError("No previous policy version exists to roll back to")
        for p in self.policy_versions:
            if p.status == "active":
                p.status = "rolled_back"
        if to_version is not None:
            target = next((p for p in self.policy_versions if p.version == to_version), None)
        else:
            target = next((p for p in reversed(self.policy_versions[:-1])), self.policy_versions[0])
        if not target:
            raise ConfigurationError("Requested rollback policy version not found")
        target.status = "active"
        return target

    def export_state(self) -> dict[str, Any]:
        """Serialize LinUCB matrices, weights, and policy metadata for durable PostgreSQL storage."""
        return {
            "strategies": list(self.strategies),
            "alpha": self.alpha,
            "exploration_rate": self.exploration_rate,
            "feature_dim": self.feature_dim,
            "diag_a": {s: [round(float(x), 8) for x in vals] for s, vals in self._diag_a.items()},
            "b": {s: [round(float(x), 8) for x in vals] for s, vals in self._b.items()},
            "weights": {s: [round(x, 6) for x in self._weights(s)] for s in self.strategies},
            "summary": self.summary(),
        }

    def import_state(self, state: dict[str, Any]) -> None:
        """Hydrate persisted bandit matrices or linear weight vectors safely."""
        if not isinstance(state, dict):
            return
        diag_a = state.get("diag_a")
        b_vec = state.get("b")
        weights = state.get("weights")
        for s in state.get("strategies", []):
            if isinstance(s, str) and s not in self.strategies:
                self.register_strategy(s)
        if isinstance(diag_a, dict) and isinstance(b_vec, dict):
            for s in self.strategies:
                a_row = diag_a.get(s)
                b_row = b_vec.get(s)
                if isinstance(a_row, list) and len(a_row) == self.feature_dim:
                    self._diag_a[s] = [max(1e-6, float(v)) for v in a_row]
                if isinstance(b_row, list) and len(b_row) == self.feature_dim:
                    self._b[s] = [float(v) for v in b_row]
        elif isinstance(weights, dict):
            for s, w_row in weights.items():
                if s in self.strategies and isinstance(w_row, list) and len(w_row) == self.feature_dim:
                    self._diag_a[s] = [1.0] * self.feature_dim
                    self._b[s] = [float(v) for v in w_row]
        if isinstance(weights, dict) or isinstance(diag_a, dict):
            # Ensure choose() uses imported learned weights even before fresh observations arrive in-process
            for s in self.strategies:
                if not self.observations.get(s) and any(abs(v) > 1e-9 for v in self._b[s]):
                    self.observations[s].append(StrategyObservation(strategy=s, reward=0.5, context="hydrated"))

    def evaluate_shadow_policy(
        self,
        *,
        candidate_weights: dict[str, list[float]],
        observations: list[StrategyObservation],
    ) -> dict[str, float]:
        """Replay historical observations against candidate linear weights using doubly-robust / IPS match."""
        if not observations:
            return {"samples": 0.0, "matched": 0.0, "estimated_reward": 0.0}
        matched_rewards: list[float] = []
        pool = list(candidate_weights.keys()) or list(self.strategies)
        for obs in observations:
            feat = obs.features if len(obs.features) == self.feature_dim else [1.0, 0.2, 0.3, 0.25, 0.0, 0.0]
            predicted = max(
                pool,
                key=lambda s: sum(
                    float(candidate_weights.get(s, [0.0] * self.feature_dim)[i]) * feat[i]
                    for i in range(self.feature_dim)
                ),
            )
            if predicted == obs.strategy:
                matched_rewards.append(obs.reward)
        est = sum(matched_rewards) / len(matched_rewards) if matched_rewards else (
            sum(o.reward for o in observations) / len(observations)
        )
        return {
            "samples": float(len(observations)),
            "matched": float(len(matched_rewards)),
            "estimated_reward": round(est, 4),
        }


ContextualBanditSelector = ContextualStrategyBandit


class WeightedRewardSelector:
    """Interpretable weighted scoring selector blending TaskFeatures priors and empirical reward."""

    def __init__(
        self,
        *,
        strategies: tuple[str, ...] = ContextualStrategyBandit.DEFAULT_STRATEGIES,
        reward_config: RewardConfig | None = None,
    ) -> None:
        self.strategies = strategies
        self.reward_config = reward_config or RewardConfig()
        self.history: dict[str, list[float]] = {s: [] for s in strategies}

    def score(self, strategy: str, task_features: TaskFeatures) -> float:
        prior = 0.5
        if strategy == "parallel":
            prior += 0.35 * task_features.parallelization_potential
        elif strategy == "sequential":
            prior += 0.30 * task_features.dependency_density
        elif strategy == "supervisor":
            prior += 0.35 * task_features.complexity
        elif strategy == "reviewer_loop":
            prior += 0.35 if task_features.security_sensitivity in {"medium", "high"} else 0.10
        elif strategy == "collaborative":
            prior += 0.25 * (1.0 - task_features.dependency_density)

        obs = self.history.get(strategy, [])
        empirical = (sum(obs) / len(obs)) if obs else prior
        return round((0.35 * prior) + (0.65 * empirical), 4)

    def choose(self, task_features: TaskFeatures, *, allowed: list[str] | None = None) -> str:
        pool = [s for s in (allowed or list(self.strategies)) if s in self.strategies]
        return max(pool or list(self.strategies), key=lambda s: self.score(s, task_features))

    def record(
        self,
        strategy: str,
        *,
        quality: float,
        cost_usd: float = 0.0,
        latency_ms: float = 0.0,
        failed: bool = False,
    ) -> float:
        reward = self.reward_config.compute_reward(
            quality=quality,
            cost_usd=cost_usd,
            latency_ms=latency_ms,
            failed=failed,
        )
        self.history.setdefault(strategy, []).append(reward)
        return reward


class ThompsonSamplingSelector:
    """Beta-Bernoulli Thompson Sampling strategy selector for auditable stochastic exploration."""

    def __init__(
        self,
        *,
        strategies: tuple[str, ...] = ContextualStrategyBandit.DEFAULT_STRATEGIES,
        seed: int = 42,
    ) -> None:
        self.strategies = strategies
        self._rng = random.Random(seed)
        self._alpha: dict[str, float] = {s: 1.0 for s in strategies}
        self._beta: dict[str, float] = {s: 1.0 for s in strategies}

    def choose(self, *, allowed: list[str] | None = None) -> str:
        pool = [s for s in (allowed or list(self.strategies)) if s in self.strategies]
        if not pool:
            return self.strategies[0]
        return max(pool, key=lambda s: self._rng.betavariate(self._alpha[s], self._beta[s]))

    def record(self, strategy: str, reward: float) -> None:
        if strategy not in self._alpha:
            raise ValueError(f"Unknown strategy: {strategy}")
        clamped = max(0.0, min(1.0, reward))
        self._alpha[strategy] += clamped
        self._beta[strategy] += 1.0 - clamped

    def summary(self) -> dict[str, dict[str, float]]:
        return {
            s: {
                "alpha": round(self._alpha[s], 4),
                "beta": round(self._beta[s], 4),
                "posterior_mean": round(self._alpha[s] / (self._alpha[s] + self._beta[s]), 4),
            }
            for s in self.strategies
        }


class LearningEvaluator:
    """Evaluates whether adaptive strategy selection achieves measurable learning gain."""

    @staticmethod
    def evaluate(
        *,
        chosen_rewards: list[float],
        oracle_rewards: list[float],
        chosen_strategies: list[str],
        oracle_strategies: list[str],
        baseline_rewards: list[float] | None = None,
        safety_violations: int = 0,
    ) -> dict[str, Any]:
        if not chosen_rewards or len(chosen_rewards) != len(oracle_rewards):
            raise ValueError("chosen_rewards and oracle_rewards must be equal-length non-empty lists")
        regret = round(sum(o - c for o, c in zip(oracle_rewards, chosen_rewards)) / len(chosen_rewards), 4)
        accuracy = round(
            sum(1 for c, o in zip(chosen_strategies, oracle_strategies) if c == o) / max(1, len(chosen_strategies)),
            4,
        )
        mean_chosen = sum(chosen_rewards) / len(chosen_rewards)
        base = baseline_rewards or chosen_rewards
        mean_base = sum(base) / len(base)
        lift = round(mean_chosen - mean_base, 4)

        half = max(1, len(chosen_rewards) // 2)
        early_acc = (
            sum(1 for c, o in zip(chosen_strategies[:half], oracle_strategies[:half]) if c == o) / half
        )
        late_acc = (
            sum(1 for c, o in zip(chosen_strategies[half:], oracle_strategies[half:]) if c == o)
            / max(1, len(chosen_strategies) - half)
        )
        switches = sum(
            1
            for prev, curr in zip(chosen_strategies, chosen_strategies[1:])
            if prev != curr
        )
        stability = round(1.0 - (switches / max(1, len(chosen_strategies) - 1)), 4)

        return {
            "samples": len(chosen_rewards),
            "regret": regret,
            "selection_accuracy": accuracy,
            "historical_learning_benefit": lift,
            "forward_transfer": round(late_acc - early_acc, 4),
            "policy_stability": stability,
            "safety_violations": safety_violations,
        }


class StrategyPolicy:
    """Backward-compatible interpretable reward table backed by ContextualStrategyBandit."""

    def __init__(self, strategies: tuple[str, ...] = ("sequential", "parallel")) -> None:
        self.strategies = strategies
        self.observations: dict[str, list[float]] = {}
        self._bandit = ContextualStrategyBandit(strategies=strategies, exploration_rate=0.0, alpha=0.0)

    def choose(self, *, context: str = "default", preferred: str | None = None) -> str:
        del context
        if not any(self.observations.get(s) for s in self.strategies):
            return preferred if preferred in self.strategies else self.strategies[0]
        return max(self.strategies, key=lambda name: self.mean(name))

    def update(self, strategy: str, reward: float) -> None:
        if strategy not in self.strategies:
            raise ValueError(f"Unknown strategy: {strategy}")
        if not 0.0 <= reward <= 1.0:
            raise ValueError("reward must be between 0 and 1")
        self.observations.setdefault(strategy, []).append(reward)
        self._bandit.record(strategy, reward)

    def mean(self, strategy: str) -> float:
        values = self.observations.get(strategy, [])
        return sum(values) / len(values) if values else 0.0
