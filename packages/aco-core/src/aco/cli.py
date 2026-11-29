from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

import httpx

from aco import Agent, ControlPlaneClient, Engine, Workflow
from aco.evaluation.benchmarks import BenchmarkSuite
from aco.graph.dag import DAG
from aco.learning.bandit import ContextualStrategyBandit, StrategyRegistry


def _load_config(path: Path = Path("aco.json")) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit("aco.json not found. Run `aco init` first.")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit(f"aco.json is not valid JSON: {exc}") from exc


def _agent_from_dict(item: dict[str, Any]) -> Agent:
    return Agent(
        agent_id=item.get("id"),
        name=item["name"],
        role=item.get("role", "General assistant"),
        instructions=item.get("instructions", "Complete the assigned task accurately."),
        provider=item.get("provider", "mock"),
        model=item.get("model", "mock-model"),
        temperature=item.get("temperature", 0.2),
        tools=item.get("allowed_tools", []),
        permissions=item.get("permissions", ["tool:execute"]),
        max_tool_calls=item.get("max_tool_calls", 5),
    )


def _validate_config(config: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if not isinstance(config.get("name"), str) or not config["name"].strip():
        errors.append("'name' must be a non-empty string")
    agents = config.get("agents", [])
    orchestrators = config.get("orchestrators", [])
    if not isinstance(agents, list) or not isinstance(orchestrators, list):
        return errors + ["'agents' and 'orchestrators' must be arrays"]
    agent_ids = [agent.get("id") for agent in agents if isinstance(agent, dict)]
    if len(agent_ids) != len(set(agent_ids)):
        errors.append("Agent IDs must be unique")
    known = set(agent_ids)
    for item in orchestrators:
        if not isinstance(item, dict):
            errors.append("Every orchestrator must be an object")
            continue
        refs = item.get("agent_ids", [])
        if not refs:
            errors.append(f"Orchestrator '{item.get('name', '<unnamed>')}' must reference at least one agent")
        if set(refs) - known:
            errors.append(
                f"Orchestrator '{item.get('name', '<unnamed>')}' references unknown agents: {sorted(set(refs) - known)}"
            )
    return errors


def _api_client() -> ControlPlaneClient:
    base_url = os.getenv("ACO_API_URL", "http://localhost:8000")
    api_key = os.getenv("ACO_API_KEY", "")
    if not api_key:
        raise SystemExit("Set ACO_API_KEY to a project-scoped API key")
    return ControlPlaneClient(base_url=base_url, api_key=api_key)


async def _remote_list() -> None:
    async with _api_client() as client:
        rows = await client.list_executions()
        for row in rows:
            print(f"{row['id']}  {row['status']:<16}  {row['input'][:80]}")


async def _remote_inspect(execution_id: str) -> None:
    async with _api_client() as client:
        row = await client.get_execution(execution_id)
        events = await client.get_execution_events(execution_id)
        print(json.dumps({"execution": row, "events": events}, indent=2, default=str))


async def _remote_cancel(execution_id: str) -> None:
    async with _api_client() as client:
        row = await client.cancel_execution(execution_id)
        print(json.dumps(row, indent=2, default=str))


async def _remote_replay(execution_id: str) -> None:
    async with _api_client() as client:
        row = await client.replay_execution(execution_id)
        print(json.dumps(row, indent=2, default=str))


async def _remote_memory(query: str, limit: int) -> None:
    async with _api_client() as client:
        rows = await client.inspect_memory(query=query, limit=limit)
        print(json.dumps(rows, indent=2, default=str))


async def _remote_learning_report() -> None:
    if os.getenv("ACO_API_KEY"):
        async with _api_client() as client:
            report = await client.learning_report()
            print(json.dumps(report, indent=2, default=str))
            return
    bandit = ContextualStrategyBandit()
    print(json.dumps({"mode": "local", "strategies": bandit.summary()}, indent=2))


def _validate_workflow_file(path: str) -> None:
    config = json.loads(Path(path).read_text(encoding="utf-8"))
    wf = Workflow.model_validate(config)
    dag = DAG(wf)
    order = [n.id for n in dag.topological_order()]
    print(json.dumps({"valid": True, "workflow": wf.name, "nodes": len(wf.nodes), "order": order}, indent=2))


async def _run_workflow(path: str, task: str | None) -> None:
    config = json.loads(Path(path).read_text(encoding="utf-8"))
    workflow = Workflow.model_validate(config)
    project = _load_config()
    agents = {_agent_from_dict(item).config.id: _agent_from_dict(item) for item in project.get("agents", [])}
    if task:
        workflow.nodes[0].description = task
    async with Engine(name=project.get("name", "aco-project")) as engine:
        result = await engine.execute_workflow(workflow, agents=agents)
    print(json.dumps(result.model_dump(mode="json"), indent=2))
    if result.status.value != "completed":
        raise SystemExit(1)


async def _doctor(config_path: Path) -> int:
    print(f"Python: {sys.version.split()[0]}")
    exit_code = 0
    if config_path.exists():
        cfg = _load_config(config_path)
        errors = _validate_config(cfg)
        print("Config aco.json: " + ("OK" if not errors else "INVALID"))
        for err in errors:
            print(f"  - {err}")
        if errors:
            exit_code = 1
        api_url = str(cfg.get("api_url") or os.getenv("ACO_API_URL", "http://localhost:8000"))
    else:
        print("Config aco.json: NOT FOUND (run `aco init` to create one)")
        api_url = os.getenv("ACO_API_URL", "http://localhost:8000")

    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            resp = await client.get(f"{api_url.rstrip('/')}/health")
            print(f"Control plane ({api_url}): OK ({resp.status_code})")
    except Exception:
        print(f"Control plane ({api_url}): offline (local SDK mode still available)")

    ollama_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    try:
        async with httpx.AsyncClient(timeout=1.5) as client:
            resp = await client.get(f"{ollama_url.rstrip('/')}/api/tags")
            print(f"Ollama ({ollama_url}): OK ({resp.status_code})")
    except Exception:
        print(f"Ollama ({ollama_url}): not detected")
    return exit_code


async def _run_benchmark(repetitions: int) -> None:
    report = await BenchmarkSuite().run(repetitions=repetitions)
    print(json.dumps(report, indent=2))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="aco", description="ACO Framework developer CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init", help="Create an ACO project scaffold")
    init.add_argument("path", nargs="?", default=".")
    sub.add_parser("dev", help="Show local development instructions")
    sub.add_parser("doctor", help="Check Python, local config, control plane, and local model availability")

    agents_cmd = sub.add_parser("agents", help="Manage locally configured agents")
    agents_sub = agents_cmd.add_subparsers(dest="agents_command", required=True)
    agents_sub.add_parser("list")
    agents_inspect = agents_sub.add_parser("inspect")
    agents_inspect.add_argument("agent_id")

    orch_cmd = sub.add_parser("orchestrators", help="Manage local orchestrators")
    orch_cmd.add_subparsers(dest="orchestrators_command", required=True).add_parser("list")

    workflows = sub.add_parser("workflows", help="Validate or run local workflow definitions")
    workflows_sub = workflows.add_subparsers(dest="workflows_command", required=True)
    val = workflows_sub.add_parser("validate")
    val.add_argument("file")
    run = workflows_sub.add_parser("run")
    run.add_argument("file")
    run.add_argument("--task")

    executions = sub.add_parser("executions", help="Manage remote control-plane executions")
    executions_sub = executions.add_subparsers(dest="executions_command", required=True)
    executions_sub.add_parser("list")
    inspect = executions_sub.add_parser("inspect")
    inspect.add_argument("execution_id")
    cancel = executions_sub.add_parser("cancel")
    cancel.add_argument("execution_id")
    replay = executions_sub.add_parser("replay")
    replay.add_argument("execution_id")

    memory_cmd = sub.add_parser("memory", help="Inspect project memory")
    memory_sub = memory_cmd.add_subparsers(dest="memory_command", required=True)
    mem_inspect = memory_sub.add_parser("inspect")
    mem_inspect.add_argument("--query", default="")
    mem_inspect.add_argument("--limit", type=int, default=20)

    strat_cmd = sub.add_parser("strategies", help="List available adaptive coordination strategies")
    strat_cmd.add_subparsers(dest="strategies_command", required=True).add_parser("list")

    learn_cmd = sub.add_parser("learning", help="Inspect adaptive strategy learning analytics")
    learn_cmd.add_subparsers(dest="learning_command", required=True).add_parser("report")

    config = sub.add_parser("config", help="Validate local ACO configuration")
    config_sub = config.add_subparsers(dest="config_command", required=True)
    config_sub.add_parser("validate")
    sub.add_parser("export", help="Print the local project configuration")
    bench = sub.add_parser("benchmark", help="Run reproducible strategy benchmark suite")
    bench.add_argument("--repetitions", type=int, default=2)
    return parser


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "init":
        target = Path(args.path)
        target.mkdir(parents=True, exist_ok=True)
        config_data = {
            "name": target.resolve().name,
            "api_url": "http://localhost:8000",
            "agents": [
                {
                    "id": "assistant",
                    "name": "assistant",
                    "role": "General assistant",
                    "provider": "mock",
                    "model": "mock-model",
                }
            ],
            "orchestrators": [{"name": "default-team", "strategy": "adaptive", "agent_ids": ["assistant"]}],
        }
        (target / "aco.json").write_text(json.dumps(config_data, indent=2), encoding="utf-8")
        (target / "main.py").write_text(
            "import asyncio\nfrom aco import Agent, Engine, Orchestrator\n\n"
            "async def main():\n    agent = Agent('assistant')\n    team = Orchestrator('default-team', [agent])\n"
            "    async with Engine() as engine:\n        result = await engine.run('Hello from ACO', orchestrator=team)\n"
            "        print(result.output)\n\n"
            "if __name__ == '__main__':\n    asyncio.run(main())\n",
            encoding="utf-8",
        )
        print(f"Initialized ACO project in {target.resolve()}")
    elif args.command == "dev":
        print(
            "Local dev commands:\n"
            "  1. Core SDK: pip install -e packages/aco-core && python main.py\n"
            "  2. Control Plane API: PYTHONPATH=apps/api:packages/aco-core/src uvicorn aco_api.main:app --reload\n"
            "  3. Worker: PYTHONPATH=apps/api:apps/worker:packages/aco-core/src python -m aco_worker.main\n"
            "  4. Web UI: cd apps/web && npm run dev"
        )
    elif args.command == "doctor":
        code = asyncio.run(_doctor(Path("aco.json")))
        if code:
            raise SystemExit(code)
    elif args.command == "agents":
        agents = _load_config().get("agents", [])
        if args.agents_command == "list":
            for agent in agents:
                print(f"{agent.get('id')}  {agent.get('name')}  {agent.get('role')}  ({agent.get('provider', 'mock')})")
        else:
            match = next((a for a in agents if a.get("id") == args.agent_id or a.get("name") == args.agent_id), None)
            if not match:
                raise SystemExit(f"Agent '{args.agent_id}' not found in aco.json")
            print(json.dumps(match, indent=2))
    elif args.command == "orchestrators":
        for item in _load_config().get("orchestrators", []):
            print(f"{item.get('name')}  {item.get('strategy')}  agents={','.join(item.get('agent_ids', []))}")
    elif args.command == "workflows":
        if args.workflows_command == "validate":
            _validate_workflow_file(args.file)
        else:
            asyncio.run(_run_workflow(args.file, args.task))
    elif args.command == "executions":
        if args.executions_command == "list":
            asyncio.run(_remote_list())
        elif args.executions_command == "inspect":
            asyncio.run(_remote_inspect(args.execution_id))
        elif args.executions_command == "cancel":
            asyncio.run(_remote_cancel(args.execution_id))
        else:
            asyncio.run(_remote_replay(args.execution_id))
    elif args.command == "memory":
        asyncio.run(_remote_memory(args.query, args.limit))
    elif args.command == "strategies":
        registry = StrategyRegistry()
        for item in registry.list():
            print(f"{item.name:<16}  min_agents={item.min_agents}  parallel={item.supports_parallel}  {item.description}")
    elif args.command == "learning":
        asyncio.run(_remote_learning_report())
    elif args.command == "config":
        errors = _validate_config(_load_config())
        if errors:
            print("Configuration invalid:")
            for error in errors:
                print(f"- {error}")
            raise SystemExit(1)
        print("Configuration is valid.")
    elif args.command == "export":
        print(json.dumps(_load_config(), indent=2))
    elif args.command == "benchmark":
        asyncio.run(_run_benchmark(args.repetitions))


if __name__ == "__main__":
    main()
