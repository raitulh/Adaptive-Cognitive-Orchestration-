# ACO Database Schema Reference

The authoritative SQLAlchemy 2.0 async models live in `apps/api/aco_api/db_models/` and are re-exported from `apps/api/aco_api/models.py`.

## Table Groups (54 tables)

- **Identity & Auth (11)**: `users`, `user_profiles`, `organizations`, `organization_members`, `organization_invitations`, `auth_sessions`, `refresh_tokens`, `email_verification_tokens`, `password_reset_tokens`, `oauth_accounts`, `api_keys`
- **Projects & Environments (6)**: `projects`, `project_members`, `environments`, `project_settings`, `model_connections`, `encrypted_secrets`
- **Framework Configuration (12)**: `agents`, `agent_versions`, `orchestrators`, `orchestrator_versions`, `workflows`, `workflow_versions`, `workflow_nodes`, `workflow_edges`, `tools`, `tool_versions`, `tool_bindings`, `execution_policies`
- **Execution System (10)**: `executions`, `execution_tasks`, `execution_steps`, `execution_events`, `execution_checkpoints`, `execution_results`, `worker_instances`, `job_queue`, `dead_letter_jobs`, `transactional_outbox`
- **Memory & Learning (9)**: `memory_items`, `memory_embeddings`, `memory_relationships`, `agent_memories`, `execution_feedback`, `strategy_registry`, `strategy_evaluations`, `learning_experiments`, `evaluation_datasets`
- **Platform Operations (6)**: `usage_records`, `audit_logs`, `webhooks`, `webhook_deliveries`, `notifications`, `system_settings`

## Tenant Isolation & Retention

Every tenant-owned table includes `organization_id` and is protected by both application-level RBAC/organization filtering and PostgreSQL Row-Level Security (`0002_full_platform_schema.py`). Soft-deleted or expired records (`memory_items.expires_at`, `auth_sessions.expires_at`) are purged on schedule according to `project_settings.retention_days`.
