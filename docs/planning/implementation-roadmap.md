# ACO implementation and production-readiness roadmap

This roadmap is deliberately evidence-based. A milestone is complete only when its acceptance checks have run and are reproducible.

## Product boundary

ACO has two products with separate trust boundaries:

1. **Core runtime (`packages/aco-core`)** — an installable Python library. It owns agent invocation, tools, orchestration policies, DAG validation/execution, and runtime events. It must work without the web control plane.
2. **Control plane (`apps/api`, `apps/worker`, `apps/web`)** — a hosted or self-managed management plane. It owns identities, organizations, projects, saved configurations, durable execution requests, and observability surfaces. It calls the core runtime through a worker; it does not duplicate core execution logic.

The control plane must remain optional. A developer should be able to run the SDK locally without creating an ACO Cloud account.

## Current baseline: v0.1 foundation

| Area | Current state | Evidence / important limitation |
|---|---|---|
| Python package | Implemented | `pip install -e packages/aco-core`; core unit tests |
| Agent/provider abstraction | Mock and OpenAI-compatible HTTP provider | Does not include separate native adapters for each vendor |
| Tool registry | Implemented | Allowlist, schema validation, permission check; no arbitrary shell tool |
| DAG | Implemented | Duplicate/unknown/self dependency checks, cycle detection, topological levels |
| Runtime scheduler | Basic async level scheduler | In-process execution; not a distributed scheduler |
| Strategies | Sequential, parallel, adaptive baseline | Adaptive is a heuristic/reward-table primitive, not learned model training |
| Hierarchy | Core child-orchestrator support | Control-plane nested hierarchy editor/execution not yet implemented |
| Memory | Process-local lexical reference store | Not durable, not vector-backed, not shared across workers |
| Control-plane auth | Registration, email verification, password reset, cookie sessions, CSRF | SMTP must be configured; no MFA/OAuth/organization invite flow |
| Tenant data | Organization-scoped query paths | No PostgreSQL RLS in this baseline; independent security audit required |
| API keys | Project-scoped, HMAC digest at rest, one-time reveal | Scope set is intentionally small; no key rotation UI or IP restrictions |
| Queue | PostgreSQL claim + lease + heartbeat + retry after abandoned lease | Redis is provisioned but not used in the durable execution path |
| Workflow editor | JSON definition save + DAG validation | Does not yet dispatch persisted workflow DAGs through worker |
| Dashboard | Real CRUD/monitoring for projects, agents, orchestrators, executions, keys | Memory/tools/models/evaluations/settings include explicit planned-state pages |
| Tests | Core test suite | Integration test is skipped when `aiosqlite` is not installed in the execution environment |

## Phase 0 — Reproducible local development

**Goal:** Any contributor can set up the repository and run the same checks.

Tasks:
- Pin and lock Python and Node dependencies in release CI.
- Keep `.env.example` safe and document every setting.
- Add database migration smoke test against PostgreSQL in CI.
- Add frontend build and type-check as required CI gates.
- Add local seed script with deterministic demo project, agents, and orchestrator.
- Add `aco doctor` checks for Python version, config validity, database reachability (when configured), and provider availability.

Acceptance:
- Fresh checkout can install core and API dependencies.
- `pytest` passes with the API integration dependency installed.
- `alembic upgrade head` succeeds against an empty PostgreSQL instance.
- `npm run typecheck` and `npm run build` pass.
- `docker compose up --build` reaches healthy API/database/web services.

## Phase 1 — Runtime contracts and execution correctness

**Goal:** Make core runtime contracts stable before adding advanced learning.

Tasks:
- Freeze versioned public schemas for `AgentConfig`, `Orchestrator`, `Workflow`, `TaskNode`, `ExecutionResult`, `Tool`, and provider responses.
- Define explicit execution-state transitions and invariants.
- Add bounded global and per-orchestrator concurrency budgets.
- Add cancellation propagation into agent/provider/tool calls.
- Add deadline propagation and cancellation-safe cleanup.
- Add durable event schema and stable correlation IDs.
- Add deterministic replay fixtures for DAG scheduling.
- Add output verification hooks and structured output validation.
- Add provider retry/backoff policy with transient/permanent error classification.

Acceptance:
- Property tests validate no task starts before dependencies complete.
- A DAG cycle always fails before any side effect.
- Concurrent independent nodes respect configured limits.
- Cancellation is observed by running nodes and does not leave orphan tasks.
- Retried nodes preserve idempotency metadata.

## Phase 2 — Durable workflow execution

**Goal:** Persist and resume full workflow graphs, not just orchestrator agent lists.

Tasks:
- Add workflow version snapshots and immutable execution-time config snapshots.
- Persist each DAG node's state, attempt, output reference, and dependency state.
- Implement atomic ready-node claiming using PostgreSQL row locks / `SKIP LOCKED`.
- Add per-node leases and fencing tokens to reject stale workers.
- Add checkpoint write/read and crash recovery integration tests.
- Add manual-approval pauses with expiring approval requests.
- Add workflow dispatch API and visual editor save/execute path.
- Store large outputs in object storage and references in PostgreSQL.

Acceptance:
- Kill a worker during a multi-node workflow; another worker resumes without rerunning completed idempotent nodes.
- Two workers never own the same unexpired node lease.
- Stale workers cannot commit a result after lease ownership changes.
- A human approval node pauses and resumes the graph correctly.

## Phase 3 — Production control-plane security

**Goal:** Harden identity and tenant boundaries before external beta users.

Tasks:
- Add organization invitations and explicit membership management.
- Add Owner/Admin/Developer/Viewer authorization checks to every mutation.
- Add PostgreSQL RLS policies with transaction-scoped tenant context.
- Add login, signup, token, and API-key rate limits backed by a distributed store.
- Add audit log records for identity, permission, configuration, secret, and execution actions.
- Add API key rotation, expiry, fine-grained scopes, and project revocation.
- Add optional MFA and OAuth only after session threat model review.
- Move secret encryption to a KMS-backed envelope encryption adapter.
- Add origin-bound CSRF tests and secure cookie tests behind TLS.
- Add SSRF protection for URL tools and metadata-service/private-IP blocking.

Acceptance:
- Cross-tenant negative tests pass for every object family.
- RLS blocks access even when application filtering is accidentally omitted.
- Revoked sessions/API keys stop working immediately.
- Secret values never appear in API output, logs, traces, or error responses.
- Rate limits are enforced consistently across API replicas.

## Phase 4 — Persistent memory and experience store

**Goal:** Replace process-local memory with tenant-scoped and auditable storage.

Tasks:
- Define a memory schema for episodic, semantic, procedural, and project facts.
- Add embedding provider contract separate from LLM generation.
- Add pgvector index and hybrid lexical/vector retrieval.
- Add namespace, visibility, retention, provenance, and deletion semantics.
- Add memory write filters and prompt-injection/untrusted-content handling.
- Add memory compaction and provenance links to execution IDs.
- Add explicit cross-agent sharing policies.

Acceptance:
- Tenant isolation tests cover vector and lexical retrieval.
- Deleted memories are not returned by either search path.
- Retrieval records provenance and source execution.
- Memory write/retrieval latency and relevance are benchmarked.

## Phase 5 — Adaptive orchestration research

**Goal:** Make adaptation measurable and safe, not a marketing label.

Tasks:
- Define a strategy action space (sequential, parallel, supervisor, hierarchical, reviewer loop, human approval).
- Define context features available before execution (task length, dependency shape, agent capabilities, tool risk, budget, historical aggregate performance).
- Define reward from a versioned evaluator (task correctness, latency, cost, recovery, constraint violations).
- Start with transparent contextual-bandit or calibrated ranking baseline.
- Keep exploration budgets and strategy allowlists configurable.
- Run offline replay before policy promotion.
- Use shadow mode and approval-gated rollout.
- Store policy versions and decision rationale.
- Add fallback-to-safe-static-policy.

Acceptance:
- Adaptive policy outperforms a pre-registered baseline on at least one benchmark without materially regressing safety or cost constraints.
- Results include confidence intervals, seeds, model/provider versions, and hardware.
- Policy rollback is one operation.
- A policy cannot promote itself without configured approval.

## Phase 6 — Observability and service operations

**Goal:** Operate multi-worker deployments safely.

Tasks:
- Export OpenTelemetry traces, metrics, and structured logs.
- Add queue age, lease expiry, worker heartbeat, provider error, and node-level latency metrics.
- Add Redis event fan-out only as a non-authoritative notification layer.
- Add dead-letter inspection/replay tools with idempotency guard.
- Add retention and redaction policies.
- Add backup/restore drills, migration runbooks, and disaster recovery objectives.
- Add load tests for API, queue claim, event stream, and worker saturation.

Acceptance:
- A staging deployment is observed through a full failure/recovery drill.
- Backup restore is demonstrated and timed.
- Alerts exist for queue backlog, worker loss, DB pool exhaustion, and provider failures.

## Phase 7 — Public release / v1.0

Release checklist:
- Stable public API and compatibility policy.
- Security review and dependency/container scans.
- Tested Python package build and installation from wheel.
- Tested Docker deployment and upgrade path.
- Documentation examples run in CI.
- Benchmarks reproducible from a clean environment.
- Known limitations published.
- License, security policy, support model, and changelog complete.

## Suggested engineering order

Do not attempt every feature at once. The recommended order is: runtime correctness → durable workflow state → control-plane security → persistent memory → adaptive policy research → observability → v1 release. The landing page and dashboard are the interface, not the core research contribution.
