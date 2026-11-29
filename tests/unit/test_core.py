import pytest
from aco import Agent, Engine, Orchestrator, TaskNode, Workflow
from aco.errors import GraphValidationError, ToolPermissionError
from aco.graph import DAG
from aco.learning import StrategyPolicy
from aco.tools import Tool, ToolRegistry


def test_dag_orders_dependencies_and_parallel_levels():
    workflow = Workflow(name="demo", nodes=[
        TaskNode(id="a", name="A", description="a", agent_id="agent-a"),
        TaskNode(id="b", name="B", description="b", agent_id="agent-b"),
        TaskNode(id="c", name="C", description="c", agent_id="agent-c", depends_on=["a", "b"]),
    ])
    dag = DAG(workflow)
    assert [[node.id for node in level] for level in dag.levels] == [["a", "b"], ["c"]]


def test_dag_rejects_cycles():
    workflow = Workflow(name="cycle", nodes=[
        TaskNode(id="a", name="A", description="a", agent_id="x", depends_on=["b"]),
        TaskNode(id="b", name="B", description="b", agent_id="x", depends_on=["a"]),
    ])
    with pytest.raises(GraphValidationError):
        DAG(workflow)


@pytest.mark.asyncio
async def test_engine_runs_agents_with_mock_provider():
    a = Agent("researcher", role="Researcher")
    b = Agent("reviewer", role="Reviewer")
    team = Orchestrator("team", [a, b], strategy="parallel")
    async with Engine() as engine:
        result = await engine.run("Explain a task graph", orchestrator=team)
    assert result.status == "completed"
    assert len(result.node_results) == 2
    assert "Explain a task graph" in result.output


@pytest.mark.asyncio
async def test_tool_requires_explicit_permission():
    registry = ToolRegistry()
    registry.register(Tool(
        name="sum", description="Add numbers", handler=lambda args: args["a"] + args["b"],
        parameters={"type":"object","properties":{"a":{"type":"number"},"b":{"type":"number"}},"required":["a","b"],"additionalProperties":False},
    ))
    with pytest.raises(ToolPermissionError):
        await registry.get("sum").execute({"a": 1, "b": 2}, set())
    assert await registry.get("sum").execute({"a": 1, "b": 2}, {"tool:execute"}) == 3


def test_strategy_policy_records_feedback():
    policy = StrategyPolicy()
    policy.update("sequential", 0.4)
    policy.update("parallel", 0.9)
    assert policy.choose() == "parallel"

@pytest.mark.asyncio
async def test_hierarchical_orchestrators_run_children():
    parent = Orchestrator("parent", [Agent("planner")], strategy="sequential")
    parent.children.append(Orchestrator("child", [Agent("worker")], strategy="parallel"))
    async with Engine() as engine:
        result = await engine.run("Create a useful plan", orchestrator=parent)
    assert result.status == "completed"
    assert "Parent context" in result.output
    assert "\n\n---\n\n" in result.output


def test_orchestrator_manager_enforces_limits():
    from aco import OrchestratorManager
    manager = OrchestratorManager(max_orchestrators=1)
    manager.register(Orchestrator("root", [Agent("a")]))
    with pytest.raises(Exception):
        manager.register(Orchestrator("overflow", [Agent("b")]))


def test_cli_init_creates_valid_runnable_scaffold(tmp_path, monkeypatch):
    import sys

    from aco.cli import main
    monkeypatch.setattr(sys, "argv", ["aco", "init", str(tmp_path)])
    main()
    config = __import__("json").loads((tmp_path / "aco.json").read_text())
    assert config["agents"][0]["id"] == "assistant"
    source = (tmp_path / "main.py").read_text()
    compile(source, str(tmp_path / "main.py"), "exec")

@pytest.mark.asyncio
async def test_engine_memory_is_process_local_and_scoped():
    engine = Engine(name="workspace-memory", memory=True)
    team = Orchestrator("team", [Agent("assistant")])
    first = await engine.run("Explain vector indexing", orchestrator=team)
    assert first.status == "completed"
    memories = await engine.memory_store.search(scope="workspace-memory", query="vector indexing")
    assert memories
    assert memories[0].metadata["execution_id"] == first.execution_id

@pytest.mark.asyncio
async def test_builtin_calculator_uses_safe_arithmetic():
    from aco.tools import create_builtin_tools
    registry = create_builtin_tools()
    tool = registry.get("calculator")
    assert await tool.execute({"expression": "(12 + 8) * 2"}, {"tool:execute"}) == 40
    with pytest.raises(Exception):
        await tool.execute({"expression": "__import__('os').system('whoami')"}, {"tool:execute"})


def test_orchestrator_manager_rejects_cycles():
    from aco import OrchestratorManager
    manager = OrchestratorManager(max_depth=4)
    root = Orchestrator("root", [Agent("a")])
    child = Orchestrator("child", [Agent("b")])
    root_id = manager.register(root)
    child_id = manager.register(child, parent_id=root_id)
    with pytest.raises(Exception):
        manager.attach_child(child_id, root_id)


def test_workflow_rejects_empty_node_list():
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        Workflow(name="empty", nodes=[])


@pytest.mark.asyncio
async def test_coordinator_can_delegate_without_running_its_own_agent():
    child = Orchestrator("child", [Agent("worker")], strategy="parallel")
    parent = Orchestrator("coordinator", [], children=[child], strategy="sequential")
    async with Engine() as engine:
        result = await engine.run("Delegate this task", orchestrator=parent)
    assert result.status == "completed"
    assert "hierarchical" in result.strategy
