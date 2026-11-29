# ADR-001: ACO owns its orchestration runtime

- Status: Accepted for the v0.x architecture
- Decision date: 2026-11-29

## Context

ACO is intended to be a developer framework, not a dashboard that merely configures another orchestration package. Relying on an external agent framework as the hidden execution runtime would make ACO's main behavior dependent on a third party and make its orchestration research difficult to isolate.

## Decision

ACO implements its own core contracts and execution path:

- Agent and orchestrator specifications.
- Provider and tool interfaces.
- DAG validation and topological scheduling.
- Execution state/result/event models.
- Sequential, parallel, and adaptive-baseline strategies.
- Strategy feedback interface.

External frameworks may later be exposed as optional interoperability adapters, but they are not required to run the core runtime.

## Consequences

Positive:
- Core behavior is testable and versioned by ACO.
- No mandatory external agent-framework dependency.
- The project can experiment with new coordination policies directly.

Costs:
- ACO must own reliability, retries, checkpoint semantics, tracing, compatibility, security, and performance work.
- Existing frameworks may have mature capabilities that ACO does not yet implement.
- The current v0.1 runtime is intentionally narrower than the complete roadmap.

## Non-goals

This decision does not claim that ACO's current implementation is more capable or faster than LangGraph, CrewAI, Google ADK, Microsoft Agent Framework, or other established systems. Comparative claims require reproducible benchmarks.
