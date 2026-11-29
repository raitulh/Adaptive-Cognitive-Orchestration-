from __future__ import annotations

import math
import platform
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from aco.agents import Agent
from aco.evaluation.verifier import VerificationEngine
from aco.learning.bandit import LearningEvaluator
from aco.memory.store import InMemoryStore, MemoryEvaluator
from aco.models import ExecutionStatus, MemoryKind, TaskNode, Workflow
from aco.orchestrators import Orchestrator


@dataclass
class BenchmarkCase:
    id: str
    category: str
    task: str
    required_substrings: list[str] = field(default_factory=list)
    agent_count: int = 2
    optimal_strategy: str = "parallel"


@dataclass
class StrategyBenchmarkMetrics:
    strategy: str
    runs: int
    success_rate: float
    mean_quality: float
    mean_latency_ms: float
    p95_latency_ms: float
    mean_tokens: float
    ci95_quality: float


class BenchmarkSuite:
    """Reproducible RQ1–RQ6 benchmark suite comparing fixed baselines against ACO adaptive execution."""

    def __init__(self, cases: list[BenchmarkCase] | None = None, *, seed: int = 42) -> None:
        self.seed = seed
        self.cases = cases or [
            BenchmarkCase(
                id="decomp-1",
                category="decomposition",
                task="Analyze dependency constraints; design modular interfaces; verify outputs",
                required_substrings=["Completed task"],
                agent_count=3,
                optimal_strategy="supervisor",
            ),
            BenchmarkCase(
                id="synth-1",
                category="research_synthesis",
                task="Compare sequential pipeline vs parallel fanout for multi-agent synthesis",
                required_substrings=["Completed task"],
                agent_count=2,
                optimal_strategy="parallel",
            ),
            BenchmarkCase(
                id="review-1",
                category="security_review",
                task="Review and audit authentication workflow against security boundaries",
                required_substrings=["Completed task"],
                agent_count=2,
                optimal_strategy="reviewer_loop",
            ),
            BenchmarkCase(
                id="short-1",
                category="simple_query",
                task="Summarize DAG cycle detection",
                required_substrings=["Completed task"],
                agent_count=2,
                optimal_strategy="sequential",
            ),
        ]

    async def run(
        self,
        *,
        strategies: tuple[str, ...] = ("sequential", "parallel", "supervisor", "reviewer_loop", "adaptive"),
        repetitions: int = 2,
    ) -> dict[str, Any]:
        from aco.engine import Engine

        verifier = VerificationEngine()
        results: list[StrategyBenchmarkMetrics] = []
        per_case_rewards: dict[str, dict[str, float]] = {c.id: {} for c in self.cases}
        adaptive_records: list[tuple[str, str, float]] = []

        ordered_strategies = sorted(strategies, key=lambda s: 1 if s == "adaptive" else 0)
        for strategy in ordered_strategies:
            latencies: list[float] = []
            qualities: list[float] = []
            tokens_list: list[int] = []
            successes = 0
            total_runs = 0

            async with Engine(name=f"bench-{strategy}", adaptive=(strategy == "adaptive"), memory=False) as engine:
                for _ in range(repetitions):
                    for case in self.cases:
                        agents = [
                            Agent(f"agent-{i+1}", role=f"Specialist {i+1}")
                            for i in range(case.agent_count)
                        ]
                        orch = Orchestrator(name=f"team-{case.id}", agents=agents, strategy=strategy)  # type: ignore[arg-type]
                        t0 = time.perf_counter()
                        res = await engine.run(case.task, orchestrator=orch)
                        elapsed_ms = (time.perf_counter() - t0) * 1000.0
                        report = verifier.evaluate(res, required_substrings=case.required_substrings)
                        chosen_clean = res.strategy.removeprefix("hierarchical-")
                        if strategy == "adaptive":
                            engine.record_strategy_feedback(chosen_clean, report.quality_score)
                            adaptive_records.append((case.id, chosen_clean, report.quality_score))
                        else:
                            prev = per_case_rewards[case.id].get(strategy)
                            per_case_rewards[case.id][strategy] = (
                                report.quality_score if prev is None else (prev + report.quality_score) / 2.0
                            )
                        total_runs += 1
                        if res.status == ExecutionStatus.COMPLETED and report.passed:
                            successes += 1
                        latencies.append(elapsed_ms)
                        qualities.append(report.quality_score)
                        tok = int(res.usage.get("input_tokens", 0) or 0) + int(res.usage.get("output_tokens", 0))
                        tokens_list.append(tok)

            sorted_lat = sorted(latencies)
            p95_idx = min(len(sorted_lat) - 1, max(0, int(math.ceil(0.95 * len(sorted_lat))) - 1))
            mean_q = sum(qualities) / len(qualities) if qualities else 0.0
            variance = sum((q - mean_q) ** 2 for q in qualities) / max(1, len(qualities) - 1) if len(qualities) > 1 else 0.0
            ci95 = 1.96 * math.sqrt(variance / max(1, len(qualities)))

            results.append(StrategyBenchmarkMetrics(
                strategy=strategy,
                runs=total_runs,
                success_rate=round(successes / max(1, total_runs), 4),
                mean_quality=round(mean_q, 4),
                mean_latency_ms=round(sum(latencies) / max(1, len(latencies)), 3),
                p95_latency_ms=round(sorted_lat[p95_idx] if sorted_lat else 0.0, 3),
                mean_tokens=round(sum(tokens_list) / max(1, len(tokens_list)), 2),
                ci95_quality=round(ci95, 4),
            ))

        rq_metrics: dict[str, Any] = {}
        if adaptive_records:
            adaptive_chosen: list[str] = []
            adaptive_rewards: list[float] = []
            oracle_strategies: list[str] = []
            oracle_rewards: list[float] = []
            case_map = {c.id: c for c in self.cases}
            for cid, chosen_s, reward_val in adaptive_records:
                adaptive_chosen.append(chosen_s)
                adaptive_rewards.append(reward_val)
                case_baselines = per_case_rewards.get(cid, {})
                if case_baselines:
                    best_s, best_r = max(case_baselines.items(), key=lambda kv: kv[1])
                    oracle_strategies.append(best_s)
                    oracle_rewards.append(best_r)
                else:
                    oracle_strategies.append(case_map[cid].optimal_strategy)
                    oracle_rewards.append(reward_val)
            rq_metrics["rq2_learning"] = LearningEvaluator.evaluate(
                chosen_rewards=adaptive_rewards,
                oracle_rewards=oracle_rewards,
                chosen_strategies=adaptive_chosen,
                oracle_strategies=oracle_strategies,
                baseline_rewards=[results[0].mean_quality] * len(adaptive_rewards) if results else None,
            )

        rq_metrics["rq3_memory"] = await self._run_memory_eval()
        rq_metrics["rq4_recovery"] = await self._run_recovery_eval()
        rq_metrics["rq5_scaling"] = await self._run_concurrency_eval()
        rq_metrics["rq6_hierarchy"] = await self._run_hierarchy_eval()

        return {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "seed": self.seed,
            "environment": {
                "python": platform.python_version(),
                "platform": platform.platform(),
                "provider": "mock",
            },
            "cases": len(self.cases),
            "repetitions": repetitions,
            "strategies": [r.__dict__ for r in results],
            "research_questions": rq_metrics,
        }

    @staticmethod
    async def _run_memory_eval() -> dict[str, float]:
        store = InMemoryStore()
        doc1 = await store.add(
            scope="bench", kind=MemoryKind.SEMANTIC,
            content="PostgreSQL RLS enforces tenant_id isolation across projects and executions",
            importance=0.9,
        )
        doc2 = await store.add(
            scope="bench", kind=MemoryKind.PROCEDURAL,
            content="Checkpoints serialize schema_version 2 JSON snapshots to recover failed DAG branches",
            importance=0.85,
        )
        await store.add(
            scope="bench", kind=MemoryKind.EPISODIC,
            content="Frontend Studio palette pairs warm sand surfaces with terracotta accents",
            importance=0.4,
        )
        return await MemoryEvaluator.evaluate(
            store,
            scope="bench",
            k=2,
            queries=[
                {"query": "PostgreSQL tenant_id isolation RLS", "relevant_ids": [doc1.id]},
                {"query": "recover failed DAG JSON checkpoint", "relevant_ids": [doc2.id]},
            ],
        )

    @staticmethod
    async def _run_recovery_eval() -> dict[str, Any]:
        from aco.engine import Engine

        a1 = Agent("worker-a", role="Worker A")
        a2 = Agent("worker-b", role="Worker B")
        wf = Workflow(
            name="recovery-bench",
            nodes=[
                TaskNode(id="step-1", name="Step 1", description="First", agent_id=a1.config.id),
                TaskNode(id="step-2", name="Step 2", description="Second", agent_id=a2.config.id, depends_on=["step-1"]),
            ],
        )
        t0 = time.perf_counter()
        async with Engine(name="bench-recovery", memory=False) as engine:
            res = await engine.execute_workflow(wf, agents={a1.config.id: a1, a2.config.id: a2})
            checkpoints_saved = len(res.checkpoints)
        return {
            "completed": res.status == ExecutionStatus.COMPLETED,
            "checkpoints_saved": checkpoints_saved,
            "duration_ms": round((time.perf_counter() - t0) * 1000.0, 3),
        }

    @staticmethod
    async def _run_concurrency_eval() -> dict[str, Any]:
        from aco.engine import Engine

        agents = [Agent(f"p-{i}", role="Parallel Worker") for i in range(4)]
        orch = Orchestrator("scale-team", agents, strategy="parallel", max_concurrency=4)
        t0 = time.perf_counter()
        async with Engine(name="bench-scale", memory=False, max_concurrency=4) as engine:
            res = await engine.run("Evaluate concurrent task dispatch across 4 workers", orchestrator=orch)
        return {
            "workers": len(agents),
            "status": res.status.value,
            "duration_ms": round((time.perf_counter() - t0) * 1000.0, 3),
        }

    @staticmethod
    async def _run_hierarchy_eval() -> dict[str, Any]:
        from aco.engine import Engine

        lead = Agent("lead", role="Architect")
        child_agent = Agent("impl", role="Engineer")
        sub_team = Orchestrator("sub-team", [child_agent], strategy="sequential")
        root_team = Orchestrator("root-team", [lead], strategy="hierarchical", children=[sub_team])
        t0 = time.perf_counter()
        async with Engine(name="bench-hierarchy", memory=False) as engine:
            res = await engine.run("Coordinate parent and sub-orchestrator engineering flow", orchestrator=root_team)
        return {
            "strategy": res.strategy,
            "status": res.status.value,
            "duration_ms": round((time.perf_counter() - t0) * 1000.0, 3),
        }
