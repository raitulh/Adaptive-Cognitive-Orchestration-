# ACO Target Architecture

ACO maintains strict separation across six architectural planes while keeping the control plane as a clean modular monolith and workers independently scalable:

1. **ACO Core (`packages/aco-core`)**: Domain schemas (`Policy`, `Workflow`, `TaskNode`, `ExecutionResult`, `Checkpoint`, `EvaluationReport`), `StateMachine`, `CognitiveCore`, `DAG` engine, `Security` (`EnvelopeCipher`, SSRF validator, secret redactor), and `TelemetryRecorder`.
2. **ACO Runtime (`Engine`, `TaskScheduler`, `RecoveryEngine`, `CoordinationEngine`)**: Async priority frontier execution, cooperative cancellation propagation, checkpoint capture/restore, idempotency tracking, and dead-letter handling.
3. **ACO Adaptive Intelligence (`StrategyRegistry`, `ContextualBanditSelector`, `ThompsonSamplingSelector`, `LearningEvaluator`)**: Context feature extraction, configurable normalized reward objectives, constraint enforcement, shadow/candidate policy evaluation, and approval-gated promotion/rollback.
4. **ACO Storage Infrastructure (`PostgreSQL + pgvector + RLS`, `Redis Streams`, `S3 Object Storage`)**: PostgreSQL is the authoritative source of truth for execution state, leases, fencing tokens, transactional outbox, and persistent memory. Redis accelerates notification delivery and rate limiting.
5. **ACO Developer Control Plane (`apps/api`, `apps/worker`, `apps/scheduler`, `apps/web`)**: Authenticated REST + SSE endpoints, RBAC (`owner > admin > developer > viewer`), durable worker pool, outbox/lease scheduler, and Next.js studios.
6. **ACO Integrations (`providers/`, `tools/`, `protocols/`)**: Vendor-independent adapters for OpenAI, Anthropic, Gemini, Ollama, OpenAI-compatible APIs, MCP JSON-RPC 2.0, and A2A.
