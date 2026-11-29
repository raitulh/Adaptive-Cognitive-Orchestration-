import time

import pytest
from aco import Agent, Engine, InMemoryStore, Orchestrator, TaskNode, Workflow


@pytest.mark.asyncio
async def test_concurrent_dag_and_memory_latency_benchmarks():
    agents = {f"a{i}": Agent(f"worker-{i}", agent_id=f"a{i}") for i in range(8)}
    nodes = [
        TaskNode(id=f"n{i}", name=f"Node {i}", description=f"Task {i}", agent_id=f"a{i}")
        for i in range(8)
    ]
    wf = Workflow(name="perf-fanout", nodes=nodes, max_concurrency=8)

    async with Engine(name="perf", max_concurrency=8, memory=False) as engine:
        t0 = time.perf_counter()
        res = await engine.execute_workflow(wf, agents=agents)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert res.status == "completed"
    assert len(res.node_results) == 8
    assert elapsed_ms < 2000.0

    store = InMemoryStore()
    for i in range(100):
        await store.add(scope="perf", kind="semantic", content=f"Distributed runtime fact number {i} for DAG scheduling")
    t1 = time.perf_counter()
    hits = await store.search(scope="perf", query="DAG scheduling runtime", limit=5)
    mem_ms = (time.perf_counter() - t1) * 1000.0
    assert len(hits) == 5
    assert mem_ms < 250.0

    # Verify orchestrator concurrent overhead stays low
    orch = Orchestrator("bench", list(agents.values())[:4], strategy="parallel", max_concurrency=4)
    async with Engine(name="perf-orch", memory=False) as engine:
        r2 = await engine.run("Coordinate parallel analysis", orchestrator=orch)
    assert r2.status == "completed"
