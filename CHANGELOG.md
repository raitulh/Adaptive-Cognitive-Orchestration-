# Changelog

## 0.2.0 (2026-11-29)

### Added & Evolved
- **Durable Execution State Machine & Frontier Scheduler**: Formal 13-status execution and 11-status task transition validation (`aco.state_machine`), non-blocking event-driven frontier DAG execution (`asyncio.wait(..., FIRST_COMPLETED)`), `continue_partial` and `on_failure` independent branch continuation, versioned JSON checkpoints (`schema_version=2`, zero pickle), monotonic worker fencing tokens, and `execution_leases`.
- **Cognitive Core & Multi-Orchestrator Coordination**: 12-feature `TaskFeatures` analysis, 7 registered strategies (`sequential`, `parallel`, `supervisor`, `collaborative`, `hierarchical`, `event_driven`, `reviewer_loop`), `StrategyRegistry`, `ConflictResolver` (`priority`, `evidence`, `supervisor_arbitration`, `human_approval`), and persisted orchestration topologies, delegations, and coordination events.
- **Adaptive Learning & Multi-Objective Optimization**: `RewardConfig`, `WeightedRewardSelector`, `ThompsonSamplingSelector`, `ContextualBanditSelector`, `LearningEvaluator` (`regret`, `selection_accuracy`, `historical_learning_benefit`, `forward_transfer`, `policy_stability`, `safety_violations`), approval-gated promotion, and safe policy rollback.
- **Persistent RRF Memory & Evaluation**: `PgMemoryStore` (`apps/api/aco_api/services/pg_memory.py`) + `InMemoryStore` with 11 `MemoryKind` scopes, Reciprocal Rank Fusion (`rrf_fuse_ranks`), deduplication, archiving, `MemoryVersion`, `MemoryAccessLog`, and `MemoryEvaluator` (`recall_at_k`, `precision_at_k`, `mrr`, `ndcg`).
- **Control Plane (67 SQLAlchemy Tables + 93 `/api/v1` Endpoints + Alembic `0003_evolution_v02`)**: Added 13 relational tables (`execution_leases`, `strategy_versions`, `learning_policies`, `learning_policy_versions`, `memory_versions`, `memory_access_logs`, `orchestrator_relationships`, `orchestration_topologies`, `delegation_records`, `coordination_events`, `evaluation_cases`, `evaluation_runs`, `benchmark_reports`), execution replay, benchmark suite API, strategy rollback, and expanded CLI/SDK commands.
- **Web Platform & Studios**: Google Sans typography system across the entire UI, Orchestration Studio live topology map, Execution Inspector with fencing tokens/replay, RRF Memory Explorer with versions and access logs, Benchmark & Evaluation Studio with RQ1–RQ6 runs and rollback, and Learning Telemetry analytics.

## 0.1.0 (2026-11-29)
- Initial ACO runtime core, FastAPI control plane, PostgreSQL worker, and Next.js v0.1 foundation.
