# ACO Memory Engine Architecture

## Memory Types
ACO models nine distinct memory scopes/kinds: `working`, `short_term`, `long_term`, `episodic`, `semantic`, `procedural`, `agent`, `shared`, `project`, `strategy`, and `execution_history`.

## Storage & Hybrid Reciprocal Rank Fusion (RRF)
- **PostgreSQL + pgvector**: Authoritative persistence for `memory_items`, `memory_embeddings`, `memory_relationships`, `memory_versions`, and `memory_access_logs`, enforced by organization-scoped Row-Level Security.
- **RRF Retrieval**: Combines vector cosine similarity rank, lexical/FTS keyword rank, importance rank, and recency rank via `sum(1 / (k + rank_i))` with metadata, time-window, agent, and project filters.
- **Deduplication & Lifecycle**: Content SHA-256 deduplication prevents redundant identical entries within a scope/kind, while TTL expiration and soft-deletion enforce retention policies.
