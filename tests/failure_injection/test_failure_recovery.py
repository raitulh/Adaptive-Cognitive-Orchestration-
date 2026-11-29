from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from aco import (
    Agent,
    Engine,
    Orchestrator,
    RecoveryEngine,
    TaskNode,
    Workflow,
)
from aco.errors import (
    CheckpointError,
    GraphValidationError,
    PermanentProviderError,
    TransientProviderError,
)
from aco.models import EdgeCondition, ExecutionStatus, LLMResponse
from aco.providers.base import ModelProvider
from aco.providers.registry import ProviderRegistry


class _FlakyProvider(ModelProvider):
    def __init__(self, fail_times: int = 1) -> None:
        self.fail_times = fail_times
        self.calls = 0

    async def generate(self, *, model, messages, temperature=0.2, tools=None, response_schema=None) -> LLMResponse:
        del model, messages, temperature, tools, response_schema
        self.calls += 1
        if self.calls <= self.fail_times:
            raise TransientProviderError("503 temporary upstream overload")
        return LLMResponse(content="Recovered output after transient error", input_tokens=10, output_tokens=8)


class _PermanentErrorProvider(ModelProvider):
    async def generate(self, *, model, messages, temperature=0.2, tools=None, response_schema=None) -> LLMResponse:
        del model, messages, temperature, tools, response_schema
        raise PermanentProviderError("400 malformed model schema")


class _TimeoutProvider(ModelProvider):
    async def generate(self, *, model, messages, temperature=0.2, tools=None, response_schema=None) -> LLMResponse:
        del model, messages, temperature, tools, response_schema
        await asyncio.sleep(2.0)
        return LLMResponse(content="Never reached", input_tokens=1, output_tokens=1)


@pytest.mark.asyncio
async def test_transient_provider_failure_retries_and_succeeds():
    registry = ProviderRegistry()
    flaky = _FlakyProvider(fail_times=2)
    registry.register("flaky", flaky)
    agent = Agent("resilient", provider="flaky", max_retries=2)
    orch = Orchestrator("resilient-team", [agent], strategy="sequential")
    async with Engine(name="fi-retry", providers=registry, memory=False) as engine:
        res = await engine.run("Execute transient retry check", orchestrator=orch)
    assert res.status == ExecutionStatus.COMPLETED
    assert flaky.calls == 3
    assert "Recovered output" in res.output


@pytest.mark.asyncio
async def test_parallel_branches_continue_under_continue_partial_and_on_failure_recovery():
    registry = ProviderRegistry()
    registry.register("perm_err", _PermanentErrorProvider())

    fast_ok = Agent("healthy-branch", role="Healthy")
    bad = Agent("failing-branch", role="Failing", provider="perm_err", max_retries=0)
    fallback = Agent("fallback-agent", role="Fallback Recovery")

    wf = Workflow(
        name="partial-failure-and-recovery",
        failure_policy="continue_partial",
        nodes=[
            TaskNode(id="branch-ok", name="Healthy Branch", description="Run fine", agent_id=fast_ok.config.id),
            TaskNode(id="branch-bad", name="Failing Branch", description="Fail hard", agent_id=bad.config.id),
            TaskNode(
                id="recover-bad",
                name="Recovery Node",
                description="Recover failed branch",
                agent_id=fallback.config.id,
                depends_on=["branch-bad"],
            ),
        ],
        edges=[
            EdgeCondition(source_node_id="branch-bad", target_node_id="recover-bad", operator="on_failure"),
        ],
    )
    async with Engine(name="fi-partial", providers=registry, memory=False) as engine:
        res = await engine.execute_workflow(
            wf,
            agents={fast_ok.config.id: fast_ok, bad.config.id: bad, fallback.config.id: fallback},
        )
    assert res.status == ExecutionStatus.COMPLETED
    assert "branch-ok" in res.node_results
    assert "recover-bad" in res.node_results
    assert "branch-bad" in res.checkpoints[-1].failed_nodes


@pytest.mark.asyncio
async def test_continue_partial_preserves_healthy_branch_when_unhandled_failure_occurs():
    registry = ProviderRegistry()
    registry.register("perm_err", _PermanentErrorProvider())

    healthy = Agent("healthy", role="Healthy")
    broken = Agent("broken", role="Broken", provider="perm_err", max_retries=0)
    wf = Workflow(
        name="partial-unhandled",
        failure_policy="continue_partial",
        nodes=[
            TaskNode(id="n-ok", name="OK Node", description="Produce output", agent_id=healthy.config.id),
            TaskNode(id="n-err", name="Error Node", description="Fail without handler", agent_id=broken.config.id),
        ],
    )
    async with Engine(name="fi-partial-err", providers=registry, memory=False) as engine:
        res = await engine.execute_workflow(
            wf,
            agents={healthy.config.id: healthy, broken.config.id: broken},
        )
    assert res.status == ExecutionStatus.FAILED
    assert "n-ok" in res.node_results
    assert "n-err" in res.checkpoints[-1].failed_nodes
    assert engine.scheduler.dead_letters


@pytest.mark.asyncio
async def test_timeout_triggers_retry_or_failure_and_checkpoint_corruption_rejected():
    registry = ProviderRegistry()
    registry.register("slow", _TimeoutProvider())
    slow_agent = Agent("slow-agent", provider="slow", timeout_seconds=0.05, max_retries=0)
    orch = Orchestrator("slow-team", [slow_agent], strategy="sequential")
    async with Engine(name="fi-timeout", providers=registry, memory=False) as engine:
        res = await engine.run("Slow execution", orchestrator=orch)
    assert res.status == ExecutionStatus.TIMED_OUT

    with pytest.raises(CheckpointError):
        RecoveryEngine.deserialize_checkpoint("{not valid json")
    with pytest.raises(CheckpointError):
        RecoveryEngine.migrate_checkpoint({"execution_id": "e1", "schema_version": 99})
    expired_payload = {
        "id": "cp-expired",
        "execution_id": "e1",
        "schema_version": 2,
        "expires_at": (datetime.now(timezone.utc) - timedelta(seconds=10)).isoformat(),
    }
    with pytest.raises(CheckpointError):
        RecoveryEngine.migrate_checkpoint(expired_payload)


def test_cyclic_workflow_rejected():
    a = Agent("a")
    wf = Workflow(
        name="cycle",
        nodes=[
            TaskNode(id="n1", name="N1", description="d1", agent_id=a.config.id, depends_on=["n2"]),
            TaskNode(id="n2", name="N2", description="d2", agent_id=a.config.id, depends_on=["n1"]),
        ],
    )
    from aco.graph import DAG

    with pytest.raises(GraphValidationError):
        DAG(wf)


@pytest.mark.asyncio
async def test_corrupt_redis_unavailable_gracefully_degrades_events_bus():
    from aco_api.services.events_bus import ExecutionEventStreamHub

    hub = ExecutionEventStreamHub()
    try:
        import redis.asyncio as aioredis

        hub._redis = aioredis.from_url("redis://127.0.0.1:6399/0", decode_responses=True)
    except Exception:
        hub._redis = None
    await hub.publish_local("exec-1", {"event_type": "execution.started", "message": "ok"})
    assert await hub.publish_stream_job("exec-1", "org-1", {"test": True}) is False
