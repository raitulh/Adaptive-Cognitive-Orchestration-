import asyncio

from aco import Agent, Engine, Orchestrator


async def main() -> None:
    research = Orchestrator(
        name="research-team",
        agents=[Agent("literature", role="Literature specialist"), Agent("analyst", role="Data analyst")],
        strategy="parallel",
    )
    engineering = Orchestrator(
        name="engineering-team",
        agents=[Agent("architect", role="Systems architect"), Agent("verifier", role="Verification engineer")],
        strategy="sequential",
    )
    meta = Orchestrator(
        name="program-director",
        agents=[],
        children=[research, engineering],
        strategy="sequential",
    )
    async with Engine(name="multi-orchestrator-demo") as engine:
        result = await engine.run("Design a fault-tolerant distributed task queue", orchestrator=meta)
        print("Status:", result.status.value)
        print("Strategy:", result.strategy)
        print("Quality:", result.evaluation.quality_score if result.evaluation else None)
        print(result.output)


if __name__ == "__main__":
    asyncio.run(main())
