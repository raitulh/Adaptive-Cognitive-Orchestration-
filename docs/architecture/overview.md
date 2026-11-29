# ACO architecture overview

## System boundaries

ACO has three runtime boundaries:

1. **Framework core** — in-process Python objects for agents, providers, tools, strategy selection, and DAG scheduling.
2. **Control plane** — FastAPI and PostgreSQL for identity, organizations, project configuration, execution records, events, and API credentials.
3. **Worker** — claims durable execution records and invokes the framework core. A lease is renewed during execution; an expired lease permits bounded recovery.

## Execution path

1. A browser session or project-scoped API key authenticates a request.
2. The API verifies that the project, orchestrator, and referenced agents belong to the same organization/project boundary.
3. The API persists an execution row and a queued event in one PostgreSQL transaction.
4. A worker claims a queued or lease-expired row using `SELECT ... FOR UPDATE SKIP LOCKED`.
5. The worker creates ACO `Agent` and `Orchestrator` objects from validated project configuration.
6. The core chooses a deterministic baseline strategy (`sequential`, `parallel`, or `adaptive`) and executes tasks.
7. Runtime events are persisted in `execution_events`; final state is written back to the execution row.

## Strategy policy

The current adaptive selector is intentionally simple and inspectable. It estimates task complexity from request length and team size, then chooses sequential or parallel execution. `StrategyPolicy` can record bounded reward observations and select the highest-scoring strategy. The policy is process-local in v0.1; persisted contextual learning requires an experiment store, explicit reward design, safety constraints, and reproducible offline evaluation.

## DAG semantics

A workflow is a set of uniquely identified task nodes and dependency IDs. The DAG validator rejects duplicate IDs, missing dependencies, self-dependencies, and cycles. Kahn topological sorting groups nodes into ready levels. Nodes in a level run concurrently under a semaphore; later levels receive predecessor output in context.

## Provider boundary

The `ModelProvider` protocol isolates inference transport. `MockProvider` is deterministic and credential-free. `OpenAICompatibleProvider` implements the chat-completions HTTP wire format. Tool calls are constrained by the agent allow-list, registered tool schemas, argument checks, and runtime permissions.

## Security boundary

- Passwords use Argon2id.
- Browser sessions are opaque random tokens; only their SHA-256 hashes are persisted.
- Session cookies are HttpOnly, SameSite=Lax, and Secure in production.
- Unsafe cookie-authenticated requests must echo the CSRF cookie value in `X-CSRF-Token`.
- Project API keys are shown once and stored as hashes; the v0.1 SDK endpoints enforce project scope and required scope.
- Every dashboard query checks the current user's organization before exposing project data.

This is a security foundation, not a substitute for an external penetration test, Postgres RLS, distributed rate limiting, secret KMS integration, and operational hardening.
