from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from aco import (
    Agent,
    ConflictResolver,
    ContextualBanditSelector,
    Engine,
    LearningEvaluator,
    MemoryEvaluator,
    Orchestrator,
    RecoveryEngine,
    RewardConfig,
    StrategyRegistry,
    TaskFeatures,
    ThompsonSamplingSelector,
    WeightedRewardSelector,
    validate_execution_transition,
    validate_task_transition,
)
from aco.cli import main as cli_main
from aco.coordination import AgentOutputCandidate
from aco.errors import InvalidStateTransitionError
from aco.evaluation.benchmarks import BenchmarkSuite
from aco.memory.store import InMemoryStore, rrf_fuse_ranks
from aco.models import ExecutionStatus, MemoryKind, TaskStatus
from aco_sdk import (
    Agent as SdkAgent,
)
from aco_sdk import (
    Engine as SdkEngine,
)
from aco_sdk import (
    Memory as SdkMemory,
)
from aco_sdk import (
    Orchestrator as SdkOrchestrator,
)
from aco_sdk import (
    Strategy as SdkStrategy,
)
from aco_sdk import (
    Task as SdkTask,
)


def test_sdk_reexports_and_strategy_registry():
    assert SdkAgent is Agent
    assert SdkEngine is Engine
    assert SdkOrchestrator is Orchestrator
    assert SdkMemory is not None
    assert SdkTask is not None
    assert SdkStrategy is not None

    reg = StrategyRegistry()
    names = reg.names()
    for expected in (
        "sequential",
        "parallel",
        "supervisor",
        "collaborative",
        "hierarchical",
        "event_driven",
        "reviewer_loop",
    ):
        assert expected in names


def test_formal_state_machines_reject_invalid_transitions():
    assert validate_execution_transition(ExecutionStatus.CREATED, ExecutionStatus.PLANNING) == ExecutionStatus.PLANNING
    with pytest.raises(InvalidStateTransitionError):
        validate_execution_transition(ExecutionStatus.COMPLETED, ExecutionStatus.RUNNING)

    assert validate_task_transition(TaskStatus.PENDING, TaskStatus.READY) == TaskStatus.READY
    with pytest.raises(InvalidStateTransitionError):
        validate_task_transition(TaskStatus.COMPLETED, TaskStatus.CLAIMED)


def test_checkpoint_v1_migration_and_json_roundtrip():
    v1_payload = {
        "id": "cp-v1",
        "execution_id": "exec-123",
        "schema_version": 1,
        "step_index": 2,
        "completed_nodes": ["n1"],
        "skipped_nodes": [],
        "node_outputs": {},
    }
    migrated = RecoveryEngine.migrate_checkpoint(v1_payload)
    assert migrated.schema_version == 2
    assert migrated.checkpoint_type == "workflow"
    encoded = RecoveryEngine.serialize_checkpoint(migrated)
    decoded = RecoveryEngine.deserialize_checkpoint(encoded)
    assert decoded.id == "cp-v1"


@pytest.mark.asyncio
async def test_reviewer_loop_strategy_and_conflict_resolver():
    a1 = Agent("generator", role="Generator")
    a2 = Agent("reviewer", role="Security Reviewer")
    orch = Orchestrator("review-team", [a1, a2], strategy="reviewer_loop")
    async with Engine(name="review-test", memory=False) as engine:
        res = await engine.run("Audit JWT rotation flow", orchestrator=orch)
    assert res.status == ExecutionStatus.COMPLETED
    assert len(res.node_results) == 3

    resolved = ConflictResolver.resolve(
        [
            AgentOutputCandidate("a1", "Draft", "Option A", priority=1, confidence=0.6, evidence_count=1),
            AgentOutputCandidate("a2", "Reviewer", "Option B verified", priority=2, confidence=0.9, evidence_count=3),
        ],
        mode="evidence",
    )
    assert resolved.winner_agent_id == "a2"
    esc = ConflictResolver.resolve(
        [
            AgentOutputCandidate("a1", "A", "One"),
            AgentOutputCandidate("a2", "B", "Two"),
        ],
        mode="human_approval",
    )
    assert esc.requires_human_approval is True


def test_selectors_reward_config_and_learning_evaluator():
    rc = RewardConfig(alpha=0.55, beta=0.15, gamma=0.10, delta=0.20)
    r_high = rc.compute_reward(quality=0.95, cost_usd=0.005, latency_ms=500.0, failed=False)
    r_fail = rc.compute_reward(quality=0.2, cost_usd=0.05, latency_ms=8000.0, failed=True)
    assert r_high > r_fail

    features = TaskFeatures(
        complexity=0.7,
        subtask_count=3,
        dependency_density=0.2,
        expected_duration_ms=2500.0,
        parallelization_potential=0.8,
        security_sensitivity="high",
    )
    weighted = WeightedRewardSelector()
    chosen = weighted.choose(features)
    weighted.record(chosen, quality=0.92, latency_ms=600.0)

    ts = ThompsonSamplingSelector()
    ts_choice = ts.choose()
    ts.record(ts_choice, 0.9)
    assert ts.summary()[ts_choice]["posterior_mean"] > 0.5

    bandit = ContextualBanditSelector()
    cand = bandit.create_candidate_policy(shadow=True)
    assert cand.status == "shadow"

    metrics = LearningEvaluator.evaluate(
        chosen_rewards=[0.7, 0.85, 0.92, 0.94],
        oracle_rewards=[0.9, 0.9, 0.95, 0.95],
        chosen_strategies=["sequential", "parallel", "parallel", "parallel"],
        oracle_strategies=["parallel", "parallel", "parallel", "parallel"],
        baseline_rewards=[0.72, 0.72, 0.72, 0.72],
    )
    assert metrics["historical_learning_benefit"] > 0
    assert metrics["forward_transfer"] > 0


@pytest.mark.asyncio
async def test_memory_rrf_dedup_archive_and_memory_evaluator():
    fused = rrf_fuse_ranks(["a", "b", "c"], ["b", "a", "d"], k=60)
    assert fused["a"] > fused["c"]

    store = InMemoryStore()
    m1 = await store.add(
        scope="proj",
        kind=MemoryKind.SEMANTIC,
        content="Monotonic fencing tokens prevent split-brain worker writes in PostgreSQL",
        deduplicate=True,
        importance=0.9,
    )
    m1_dup = await store.add(
        scope="proj",
        kind=MemoryKind.SEMANTIC,
        content="Monotonic fencing tokens prevent split-brain worker writes in PostgreSQL",
        deduplicate=True,
        importance=0.95,
    )
    assert m1.id == m1_dup.id
    assert m1_dup.importance == 0.95

    m2 = await store.add(
        scope="proj",
        kind=MemoryKind.PROCEDURAL,
        content="RRF merges lexical BM25 rank and dense vector cosine similarity",
        importance=0.85,
    )
    eval_res = await MemoryEvaluator.evaluate(
        store,
        scope="proj",
        k=2,
        queries=[
            {"query": "fencing tokens PostgreSQL worker", "relevant_ids": [m1.id]},
            {"query": "RRF lexical vector cosine", "relevant_ids": [m2.id]},
        ],
    )
    assert eval_res["recall_at_k"] == 1.0
    assert eval_res["mrr"] == 1.0
    assert len(store.access_logs()) == 2
    assert await store.archive(m2.id) is True


@pytest.mark.asyncio
async def test_rq1_through_rq6_benchmark_suite():
    report = await BenchmarkSuite().run(repetitions=1)
    assert "research_questions" in report
    rq = report["research_questions"]
    for key in ("rq2_learning", "rq3_memory", "rq4_recovery", "rq5_scaling", "rq6_hierarchy"):
        assert key in rq


def test_cli_v02_commands(tmp_path: Path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["aco", "init", "."])
    cli_main()
    capsys.readouterr()

    monkeypatch.setattr(sys, "argv", ["aco", "agents", "inspect", "assistant"])
    cli_main()
    out = json.loads(capsys.readouterr().out)
    assert out["id"] == "assistant"

    wf_file = tmp_path / "wf.json"
    wf_file.write_text(
        json.dumps({"name": "demo-wf", "nodes": [{"id": "n1", "name": "N1", "description": "Hello", "agent_id": "assistant"}]}),
        encoding="utf-8",
    )
    monkeypatch.setattr(sys, "argv", ["aco", "workflows", "validate", str(wf_file)])
    cli_main()
    val_out = json.loads(capsys.readouterr().out)
    assert val_out["valid"] is True

    monkeypatch.setattr(sys, "argv", ["aco", "strategies", "list"])
    cli_main()
    strat_out = capsys.readouterr().out
    assert "reviewer_loop" in strat_out

    monkeypatch.setattr(sys, "argv", ["aco", "learning", "report"])
    cli_main()
    learn_out = json.loads(capsys.readouterr().out)
    assert learn_out["mode"] == "local"
