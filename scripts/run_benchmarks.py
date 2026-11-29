from __future__ import annotations

import asyncio
import json

from aco.evaluation.benchmarks import BenchmarkSuite


async def main() -> None:
    report = await BenchmarkSuite().run(repetitions=3)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
