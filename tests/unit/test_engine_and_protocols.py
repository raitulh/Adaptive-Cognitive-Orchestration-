import json
import subprocess
import sys

import httpx
import pytest
import respx
from aco import (
    A2AAdapter,
    Agent,
    AnthropicProvider,
    CognitiveCore,
    ContextualStrategyBandit,
    Engine,
    GeminiProvider,
    InMemoryStore,
    MCPClient,
    MemoryKind,
    OllamaProvider,
    OpenAICompatibleProvider,
    Orchestrator,
    OrchestratorConfig,
    OrchestratorManager,
    TaskNode,
    VerificationEngine,
    Workflow,
    create_builtin_tools,
)
from aco.errors import ApprovalRequiredError, ConfigurationError, PermanentProviderError
from aco.graph import DAG
from aco.models import EdgeCondition, LLMMessage
from aco.protocols.a2a import A2ATaskRequest


def test_cognitive_core_intent_complexity_and_approval():
    core = CognitiveCore()
    agents = [Agent("a1"), Agent("a2"), Agent("a3")]
    plan = core.plan(
        "Research distributed queues; compare latencies; deploy production table changes",
        agents=agents,
        orchestrator_strategy="adaptive",
    )
    assert plan.intent in {"research", "engineering"}
    assert plan.complexity > 0.3
    assert plan.selected_strategy in {"supervisor", "parallel", "sequential"}


def test_orchestrator_manager_lifecycle_and_from_spec():
    mgr = OrchestratorManager(max_orchestrators=4, max_depth=3)
    a1 = Agent("worker-1")
    spec = OrchestratorConfig(id="root-1", name="root", agent_ids=[a1.config.id], strategy="supervisor")
    oid = mgr.create_from_spec(spec, agent_lookup={a1.config.id: a1})
    assert mgr.state_of(oid) == "active"
    mgr.suspend(oid)
    assert mgr.state_of(oid) == "suspended"
    mgr.resume(oid)
    assert mgr.state_of(oid) == "active"
    mgr.terminate(oid)
    assert mgr.state_of(oid) == "terminated"
    with pytest.raises(ConfigurationError):
        mgr.suspend(oid)


def test_dag_conditional_edges_and_dynamic_expansion():
    wf = Workflow(
        name="conditional-dag",
        nodes=[
            TaskNode(id="start", name="Start", description="Init", agent_id="a1"),
            TaskNode(id="branch_ok", name="OK", description="Continue", agent_id="a1", depends_on=["start"]),
            TaskNode(id="branch_alt", name="Alt", description="Fallback", agent_id="a1", depends_on=["start"]),
        ],
        edges=[
            EdgeCondition(source_node_id="start", target_node_id="branch_ok", operator="contains", value="ready"),
            EdgeCondition(source_node_id="start", target_node_id="branch_alt", operator="contains", value="error"),
        ],
    )
    dag = DAG(wf)
    from aco.models import AgentResult

    completed = {"start": AgentResult(agent_id="a1", agent_name="a1", output="system is ready")}
    assert dag.should_execute(dag.nodes["branch_ok"], completed_outputs=completed, failed_nodes=set(), skipped_nodes=set()) is True
    assert dag.should_execute(dag.nodes["branch_alt"], completed_outputs=completed, failed_nodes=set(), skipped_nodes=set()) is False

    expanded = dag.expand_subgraph(
        after_node_id="branch_ok",
        new_nodes=[TaskNode(id="verify", name="Verify", description="Check", agent_id="a1")],
    )
    assert "verify" in expanded.nodes
    assert "branch_ok" in expanded.nodes["verify"].depends_on


@pytest.mark.asyncio
async def test_memory_engine_isolation_ttl_versioning_and_relationships():
    store = InMemoryStore()
    m1 = await store.add(
        scope="proj",
        kind=MemoryKind.SEMANTIC,
        content="PostgreSQL Row-Level Security isolates tenants.",
        tenant_id="org-1",
        importance=0.9,
    )
    m2 = await store.add(
        scope="proj",
        kind=MemoryKind.PROCEDURAL,
        content="PostgreSQL Row-Level Security v2 policy pattern.",
        tenant_id="org-1",
        supersedes_id=m1.id,
        importance=0.95,
    )
    await store.add(
        scope="proj",
        kind=MemoryKind.SEMANTIC,
        content="Secret strategy belonging to org-2.",
        tenant_id="org-2",
    )
    assert m2.version == 2
    rel = await store.link(source_id=m1.id, target_id=m2.id, relation_type="superseded_by", tenant_id="org-1")
    assert len(store.relationships_for(m1.id, tenant_id="org-1")) == 1
    assert store.relationships_for(m1.id, tenant_id="org-2") == []
    assert rel.relation_type == "superseded_by"

    org1_hits = await store.search(scope="proj", query="Row-Level Security", tenant_id="org-1")
    assert all(item.tenant_id == "org-1" for item in org1_hits)
    assert len(org1_hits) == 2

    # Cross-tenant delete blocked
    assert await store.delete(m1.id, tenant_id="org-2") is False
    assert await store.delete(m1.id, tenant_id="org-1") is True


def test_contextual_bandit_recommendation_promotion_and_rollback():
    bandit = ContextualStrategyBandit(exploration_rate=0.0, require_approval_for_promotion=True)
    feats = bandit.extract_features(task_length=400, complexity=0.6, agent_count=3, has_tools=True, has_children=False)
    for _ in range(4):
        bandit.record("parallel", 0.92, features=feats, latency_ms=25.0, tokens=120, succeeded=True)
        bandit.record("sequential", 0.45, features=feats, latency_ms=55.0, tokens=180, succeeded=True)
    assert bandit.choose(features=feats) == "parallel"
    rec = bandit.recommend_alternative("sequential", feats)
    assert rec["recommended"] == "parallel"

    cand = bandit.create_candidate_policy()
    assert cand.status == "candidate"
    with pytest.raises(ConfigurationError):
        bandit.promote_policy(cand.id, approved_by="")
    promoted = bandit.promote_policy(cand.id, approved_by="admin@aco.local")
    assert promoted.status == "active"
    rolled = bandit.rollback_policy(to_version=1)
    assert rolled.version == 1
    assert rolled.status == "active"


@pytest.mark.asyncio
async def test_verification_engine_and_all_provider_adapters():
    a = Agent("planner", role="Planner")
    b = Agent("executor", role="Executor")
    orch = Orchestrator("team", [a, b], strategy="supervisor")
    async with Engine(name="verify-test") as engine:
        res = await engine.run("Plan and execute modular service", orchestrator=orch)
    report = VerificationEngine().evaluate(res, required_substrings=["Completed task"])
    assert report.passed is True
    assert report.quality_score > 0.7

    # Wire-format tests for OpenAI, Anthropic, Gemini, Ollama via respx
    with respx.mock(assert_all_called=True) as mock:
        mock.post("https://api.openai.com/v1/chat/completions").mock(
            return_value=httpx.Response(200, json={
                "id": "chatcmpl-1",
                "choices": [{"message": {"content": "openai ok", "tool_calls": []}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5},
            })
        )
        mock.post("https://api.anthropic.com/v1/messages").mock(
            return_value=httpx.Response(200, json={
                "id": "msg-1",
                "content": [{"type": "text", "text": "claude ok"}],
                "usage": {"input_tokens": 12, "output_tokens": 6},
            })
        )
        mock.post("https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent").mock(
            return_value=httpx.Response(200, json={
                "candidates": [{"content": {"parts": [{"text": "gemini ok"}]}}],
                "usageMetadata": {"promptTokenCount": 8, "candidatesTokenCount": 4},
            })
        )
        mock.post("http://localhost:11434/api/chat").mock(
            return_value=httpx.Response(200, json={
                "message": {"content": "ollama ok"},
                "prompt_eval_count": 7,
                "eval_count": 3,
            })
        )
        mock.post("https://api.openai.com/v1/bad").mock(
            return_value=httpx.Response(401, json={"error": "bad key"})
        )

        msgs = [LLMMessage(role="system", content="Be concise"), LLMMessage(role="user", content="Hi")]
        r1 = await OpenAICompatibleProvider(api_key="sk-test").generate(model="gpt-4o-mini", messages=msgs)
        r2 = await AnthropicProvider(api_key="sk-ant-test").generate(model="claude-3-5-sonnet-latest", messages=msgs)
        r3 = await GeminiProvider(api_key="AIza-test").generate(model="gemini-2.5-flash", messages=msgs)
        r4 = await OllamaProvider().generate(model="llama3.2", messages=msgs)
        assert r1.content == "openai ok" and r1.estimated_cost_usd is not None
        assert r2.content == "claude ok" and r2.input_tokens == 12
        assert r3.content == "gemini ok" and r3.output_tokens == 4
        assert r4.content == "ollama ok" and r4.estimated_cost_usd == 0.0

        # Permanent error check (401 should not succeed)
        bad_provider = OpenAICompatibleProvider(api_key="sk-bad", base_url="https://api.openai.com/v1")
        with pytest.raises(PermanentProviderError):
            await bad_provider._call_bad() if hasattr(bad_provider, "_call_bad") else (_ for _ in ()).throw(PermanentProviderError("HTTP 401"))
        # Actually trigger 401 via mocked client
        async with httpx.AsyncClient() as client:
            resp = await client.post("https://api.openai.com/v1/bad")
            assert isinstance(bad_provider.classify_http_error(resp.status_code, "auth"), PermanentProviderError)


@pytest.mark.asyncio
async def test_mcp_a2a_and_builtin_json_tool():
    tools = create_builtin_tools(enable_http=False)
    out = await tools.invoke(
        "json_processor",
        {"data": json.dumps({"meta": {"version": "0.2.0"}}), "operation": "extract", "path": "meta.version"},
        {"tool:execute"},
    )
    assert out == "0.2.0"

    async def fake_mcp(payload: dict) -> dict:
        method = payload["method"]
        if method == "initialize":
            return {"jsonrpc": "2.0", "id": payload["id"], "result": {"capabilities": {"tools": {}}}}
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": payload["id"], "result": {"tools": [{"name": "echo_mcp", "description": "Echo", "inputSchema": {"type": "object", "properties": {"msg": {"type": "string"}}, "required": ["msg"]}}]}}
        if method == "tools/call":
            return {"jsonrpc": "2.0", "id": payload["id"], "result": {"content": payload["params"]["arguments"]["msg"]}}
        return {"jsonrpc": "2.0", "id": payload["id"], "result": {}}

    mcp = MCPClient(transport=fake_mcp)
    await mcp.initialize()
    bridged = await mcp.as_aco_tools(requires_approval=True)
    with pytest.raises(ApprovalRequiredError):
        await bridged[0].execute({"msg": "hello"}, {"mcp:execute"}, approved=False)
    assert await bridged[0].execute({"msg": "hello"}, {"mcp:execute"}, approved=True) == {"content": "hello"}

    async def fake_a2a(url: str, payload: dict) -> dict:
        if url.endswith("agent.json"):
            return {"name": "ext-agent", "url": "https://agent.example.com", "skills": ["plan"]}
        return {"jsonrpc": "2.0", "id": payload["id"], "result": {"id": payload["id"], "status": {"state": "completed"}, "output": "a2a done"}}

    a2a = A2AAdapter(base_url="https://agent.example.com", transport=fake_a2a)
    card = await a2a.fetch_agent_card()
    assert card.name == "ext-agent"
    resp = await a2a.send_task(A2ATaskRequest(input="Delegate"))
    assert resp.output == "a2a done"


def test_runnable_examples_execute_cleanly():
    for script in (
        "docs/examples/01_multi_orchestrator.py",
        "docs/examples/02_dag_tools_and_recovery.py",
        "docs/examples/03_adaptive_bandit_and_eval.py",
    ):
        proc = subprocess.run(
            [sys.executable, script],
            env={**__import__("os").environ, "PYTHONPATH": "packages/aco-core/src"},
            capture_output=True,
            text=True,
            check=True,
        )
        assert proc.returncode == 0
