import asyncio

import pytest
from aco import Agent, Engine, RecoveryEngine, TaskNode, Workflow
from aco.errors import TransientProviderError
from aco.models import ExecutionStatus, LLMResponse
from aco.providers.base import ModelProvider


class SlowOrFlakyProvider(ModelProvider):
    def __init__(self, *, fail_times: int = 0, delay: float = 0.0) -> None:
        self.fail_times = fail_times
        self.delay = delay
        self.calls = 0

    async def generate(self, *, model, messages, temperature=0.2, tools=None, response_schema=None):
        del model, messages, temperature, tools, response_schema
        self.calls += 1
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.calls <= self.fail_times:
            raise TransientProviderError("HTTP 503 temporary overload")
        return LLMResponse(content=f"recovered on call {self.calls}", input_tokens=5, output_tokens=5)


@pytest.mark.asyncio
async def test_scheduler_retries_transient_error_and_records_checkpoint():
    flaky = SlowOrFlakyProvider(fail_times=2)
    agent = Agent("worker", provider="flaky", model="test", max_retries=2)
    wf = Workflow(
        name="retry-dag",
        nodes=[TaskNode(id="n1", name="Flaky Node", description="run", agent_id=agent.config.id, max_retries=2)],
    )
    async with Engine(name="retry-test") as engine:
        engine.providers.register("flaky", flaky)
        res = await engine.execute_workflow(wf, agents={agent.config.id: agent})
    assert res.status == ExecutionStatus.COMPLETED
    assert flaky.calls == 3
    assert res.node_results["n1"].attempts == 3
    assert len(res.checkpoints) == 1


@pytest.mark.asyncio
async def test_human_approval_gate_pauses_and_resumes_without_rerunning_completed():
    counter = SlowOrFlakyProvider(fail_times=0)
    a1 = Agent("prep", provider="counted", model="m")
    a2 = Agent("finish", provider="counted", model="m")
    wf = Workflow(
        name="approval-dag",
        nodes=[
            TaskNode(id="prep", name="Prepare", description="step 1", agent_id=a1.config.id),
            TaskNode(id="gate", name="Human Approval", description="approve", node_type="human_approval", depends_on=["prep"]),
            TaskNode(id="finish", name="Finish", description="step 2", agent_id=a2.config.id, depends_on=["gate"]),
        ],
    )
    async with Engine(name="approval-test") as engine:
        engine.providers.register("counted", counter)
        paused = await engine.execute_workflow(
            wf,
            agents={a1.config.id: a1, a2.config.id: a2},
            execution_id="exec-approve-1",
        )
        assert paused.status == ExecutionStatus.WAITING_APPROVAL
        assert counter.calls == 1

        resumed = await engine.execute_workflow(
            wf,
            agents={a1.config.id: a1, a2.config.id: a2},
            execution_id="exec-approve-1",
            approved_nodes={"gate"},
        )
        assert resumed.status == ExecutionStatus.COMPLETED
        # 'prep' reused from checkpoint; only 'finish' ran on resume!
        assert counter.calls == 2


@pytest.mark.asyncio
async def test_cooperative_cancellation_stops_workflow():
    slow = SlowOrFlakyProvider(delay=0.05)
    a = Agent("slow", provider="slow", model="m")
    wf = Workflow(
        name="cancel-dag",
        nodes=[
            TaskNode(id="s1", name="Step 1", description="1", agent_id=a.config.id),
            TaskNode(id="s2", name="Step 2", description="2", agent_id=a.config.id, depends_on=["s1"]),
        ],
    )
    async with Engine(name="cancel-test") as engine:
        engine.providers.register("slow", slow)
        engine.cancel("exec-cancel-1")
        with pytest.raises(Exception):
            await engine.execute_workflow(wf, agents={a.config.id: a}, execution_id="exec-cancel-1")


def test_recovery_replan_replaces_failed_node():
    wf = Workflow(
        name="replan",
        nodes=[
            TaskNode(id="n1", name="Primary", description="do x", agent_id="broken-agent"),
            TaskNode(id="n2", name="Downstream", description="use x", agent_id="healthy-agent", depends_on=["n1"]),
        ],
    )
    replanned = RecoveryEngine.replan_workflow(
        wf, failed_node_id="n1", fallback_agent_id="healthy-agent", reason="Timeout"
    )
    assert replanned.nodes[0].agent_id == "healthy-agent"
    assert replanned.nodes[1].depends_on == ["n1-recovery"]
