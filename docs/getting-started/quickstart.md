# Quickstart

## Install the core

```bash
python -m pip install -e packages/aco-core
```

## Run an agent team

```python
import asyncio
from aco import Agent, Engine, Orchestrator

async def main():
    orchestrator = Orchestrator(
        name="sample-team",
        agents=[
            Agent("researcher", role="Find relevant considerations"),
            Agent("reviewer", role="Review the task result"),
        ],
        strategy="parallel",
    )
    async with Engine() as engine:
        result = await engine.run("Draft a checklist for a reliable API", orchestrator=orchestrator)
        print(result.status)
        print(result.output)

asyncio.run(main())
```

The default mock provider returns deterministic placeholder output. It verifies runtime wiring but is not an LLM. For real model calls, create an `OpenAICompatibleProvider` and register it in `ProviderRegistry`.

## Build and validate a DAG

```python
from aco import Workflow, TaskNode
from aco.graph import DAG

workflow = Workflow(name="pipeline", nodes=[
    TaskNode(id="research", name="Research", description="Gather context", agent_id="researcher"),
    TaskNode(id="review", name="Review", description="Review findings", agent_id="reviewer", depends_on=["research"]),
])
print([node.id for node in DAG(workflow).topological_order()])
```
