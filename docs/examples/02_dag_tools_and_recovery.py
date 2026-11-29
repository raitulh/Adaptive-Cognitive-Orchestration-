import asyncio

from aco import Agent, Engine, TaskNode, Workflow, create_builtin_tools


async def main() -> None:
    tools = create_builtin_tools()
    planner = Agent(name="planner", role="Math planner", tools=["calculator"], permissions=["tool:execute"])
    reviewer = Agent(name="reviewer", role="Reviewer")

    workflow = Workflow(
        name="dag-tool-example",
        nodes=[
            TaskNode(
                id="compute",
                name="Compute metric",
                description="[tool_call:calculator:{\"expression\": \"(18 + 6) * 3\"}]",
                agent_id=planner.config.id,
            ),
            TaskNode(
                id="review",
                name="Review metric",
                description="Verify the computed metric and summarize.",
                agent_id=reviewer.config.id,
                depends_on=["compute"],
            ),
        ],
    )
    async with Engine(name="dag-tools-demo", tools=tools) as engine:
        result = await engine.execute_workflow(
            workflow,
            agents={planner.config.id: planner, reviewer.config.id: reviewer},
        )
        print("Status:", result.status.value)
        print("Checkpoints:", len(result.checkpoints))
        print(result.output)


if __name__ == "__main__":
    asyncio.run(main())
