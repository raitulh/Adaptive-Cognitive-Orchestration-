# ACO Framework Technical Audit (`v0.1.0 → v0.2.0`)

## 1. Repository Inspection Summary

This audit reflects direct inspection and execution of the existing `aco-framework-v0.1.0` codebase and test suite.

### Implemented in v0.1.0 (Verified)
- `packages/aco-core`: `Engine`, `Agent`, `Orchestrator`, `OrchestratorManager` (depth/cycle guards), Kahn topological `DAG`, `MockProvider`, `OpenAICompatibleProvider`, permission-checked `ToolRegistry`, AST-safe `calculator`, `restricted_file_reader`, process-local `InMemoryStore`, basic `StrategyPolicy`, and starter `cli.py`.
- `apps/api`: FastAPI auth (Argon2id, HttpOnly session cookie, CSRF check), project/agent/orchestrator/workflow CRUD, `executions`, `api_keys` (HMAC digest, one-time reveal), and `/api/v1/sdk/executions`.
- `apps/worker`: PostgreSQL `SKIP LOCKED` claim loop, lease expiration & heartbeat renewal, stale-worker `worker_id` guard.
- `apps/web`: Landing page, auth/recovery forms, dashboard overview, projects/agents/orchestrators/executions/api-keys CRUD, workflow JSON validator.

### Identified Bugs, Gaps, & Weaknesses Found
1. **CSRF bug on SDK Bearer endpoints (v0.1.0 test failure)**: `enforce_csrf` in `apps/api/aco_api/security.py` rejected `/api/v1/sdk/executions` with `403 CSRF validation failed` whenever a browser session cookie existed on the client jar even when `Authorization: Bearer aco_live_...` was sent. *(Fixed in v0.2)*
2. **Placeholder Dashboard Pages**: `memory`, `tools`, `models`, `evaluations`, and `settings` rendered static `<Placeholder />` components, and `analytics` / `team` routes were absent.
3. **Missing Core Subsystems**:
   - No formal execution/task state-machine transition validator.
   - Level-based DAG barrier aborted unrelated branches on a sibling failure and lacked `reviewer_loop`, `human_approval` gate checkpoints, and non-blocking event-driven branch execution.
   - `Execution` and `ExecutionTask` lacked monotonic `fencing_token` / `version` optimistic concurrency columns.
   - `StrategyPolicy` was an in-process unweighted average table without contextual features, Thompson Sampling / LinUCB, normalized reward formula (`alpha*Quality - beta*Cost - gamma*Latency - delta*FailurePenalty`), or persisted learning evaluation.
   - Memory lacked PostgreSQL durability (`PgMemoryStore`), Reciprocal Rank Fusion (RRF), TTL/versioning/relationships, access logging, and retrieval evaluation (`Recall@K`, `Precision@K`, `MRR`, `nDCG`).
   - Missing native `AnthropicProvider`, `GeminiProvider`, `OllamaProvider`, `MCPClient`, `A2AAdapter`, `http_client` SSRF guard, and `json_processor`.
   - Missing CLI subcommands (`agents inspect`, `workflows validate`, `executions cancel/replay`, `memory inspect`, `strategies list`, `learning report`).
   - Missing database tables for `execution_leases`, `strategy_versions`, `learning_policies`, `memory_versions`, `memory_access_logs`, `orchestrator_relationships`, `orchestration_topologies`, `delegation_records`, `coordination_events`, `evaluation_cases`, `evaluation_runs`, `benchmark_reports`.

## 2. Dependency Map & Upgrade Order

```
Priority 0: State Machine + Fencing + Frontier DAG + Versioned Checkpoints + Worker Recovery
    ↓
Priority 1: StrategyRegistry (7 patterns) + Context Analyzer + Bandits (A/B/C) + Reward + LearningEvaluator
    ↓
Priority 2: Persistent PgMemoryStore + RRF Hybrid Retrieval + Access Logs + MemoryEvaluator
    ↓
Priority 3: Dynamic Multi-Orchestrator + ConflictResolver + Delegation/Coordination Persistence
    ↓
Priority 4/5: Full 17-command CLI + Native Providers + MCP/A2A + Verification/Benchmarks (RQ1-RQ6)
    ↓
Priority 6: Control Plane APIs + Migration 0003 + Orchestration/Inspector/Learning/Memory/Benchmark Studios
```
