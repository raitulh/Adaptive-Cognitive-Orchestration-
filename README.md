# ACO Framework — Adaptive Cognitive Orchestration

> **One Intelligence. Multiple Orchestrators. Adaptive Execution.**

ACO is an independent, Python-first AI orchestration runtime paired with a PostgreSQL-backed developer control plane. It owns its own Cognitive Core, Meta-Orchestrator, Dynamic Orchestrator Manager, Cognitive DAG engine, Priority Scheduler, Memory Engine, Recovery Checkpoints, Verification Engine, and Contextual-Bandit Strategy Selector—without wrapping LangGraph, CrewAI, Agno, or AutoGen.

## Repository Layout

- `packages/aco-core`: Independent Python orchestration engine (`aco-framework`), providers (`mock`, `openai_compatible`, `anthropic`, `gemini`, `ollama`), SSRF-safe built-in tools, MCP/A2A adapters, CLI (`aco`), and SDK client.
- `packages/aco-sdk`, `packages/aco-cli`, `packages/aco-integrations`, `packages/aco-types`: Modular workspace entry packages re-exporting from `aco-core`.
- `apps/api`: Modular FastAPI Control Plane (`/api/v1/*`) with Argon2id, HttpOnly sessions, refresh token rotation, TOTP MFA, RBAC, PostgreSQL RLS context, Transactional Outbox, Redis Streams SSE bridge, and envelope-encrypted secrets.
- `apps/worker`: Durable PostgreSQL + Redis worker executing orchestrator hierarchies and persisted DAG workflows with leases, fencing, heartbeats, checkpoints, and human-approval resume.
- `apps/scheduler`: Background scheduler relaying outbox records, reclaiming abandoned leases, and enforcing retention policies.
- `apps/web`: Next.js App Router editorial web platform, interactive landing page, searchable 26-topic documentation hub, auth flows, visual DAG workflow studio, and all 14 live dashboard modules.
- `database/`: Alembic migrations (54-table schema, PostgreSQL Row-Level Security, pgvector & GIN full-text search).
- `infrastructure/`: Nginx ingress config, Kubernetes manifests + HPA, Prometheus & OpenTelemetry configs.
- `scripts/`: `seed.py` deterministic demo data and `run_benchmarks.py` reproducible strategy benchmark harness.
- `tests/`: Unit, integration, runtime, security, and performance suites.

## Quick Start (Python SDK)

```bash
python -m pip install -e packages/aco-core
aco init my-project
```

```python
import asyncio
from aco import Engine, Agent, Orchestrator

async def main():
    researcher = Agent(name="researcher", role="Research specialist")
    developer = Agent(name="developer", role="Software engineer")
    team = Orchestrator(name="development-team", agents=[researcher, developer], strategy="adaptive")
    async with Engine(name="my-project", adaptive=True, memory=True) as engine:
        result = await engine.run("Research and build a modular API", orchestrator=team)
        print(result.status, result.execution_id)
        print(result.output)

asyncio.run(main())
```

## Full Stack via Docker Compose

```bash
cp .env.example .env
# Replace SECRET_KEY, ENCRYPTION_KEY, and POSTGRES_PASSWORD in .env
docker compose up --build
```

Open `http://localhost:3000` (Web UI) and `http://localhost:8000/api/docs` (OpenAPI docs).

## Verification Commands

```bash
ruff check packages/aco-core/src apps/api apps/worker apps/scheduler tests
mypy packages/aco-core/src
pytest -v
cd apps/web && npm run typecheck && npm run lint && npm run build
```

## License

Apache-2.0. See [LICENSE](LICENSE).
