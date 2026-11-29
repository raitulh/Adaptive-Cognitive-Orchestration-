# ACO Multi-Orchestrator Architecture

## Meta-Orchestrator & Dynamic Topology
`MetaOrchestrator` receives objectives, runs `CognitiveCore` analysis, consults the active strategy selector, and instantiates validated sub-orchestrators via `OrchestratorManager` from declarative `OrchestratorConfig` specs—never arbitrary generated code.

## Lifecycle & Budgets
`OrchestratorManager` tracks `active`, `suspended`, and `terminated` states, enforces `max_orchestrators` and `max_depth`, rejects hierarchy cycles, and propagates parent-child delegation constraints.

## Conflict Resolution
When multiple sub-orchestrators or collaborative agents produce diverging outputs, `ConflictResolver` supports `priority`, `evidence` (structured verification score comparison), `supervisor_arbitration`, and `human_approval` escalation while recording `DelegationRecord` and `CoordinationEvent` audit entries.
