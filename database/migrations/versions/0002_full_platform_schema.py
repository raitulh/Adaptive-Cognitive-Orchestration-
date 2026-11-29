"""Full ACO v0.2 platform schema, pgvector/FTS indexes, and PostgreSQL Row-Level Security policies.

Revision ID: 0002_full_platform_schema
Revises: 0001_initial
"""
from __future__ import annotations

from alembic import context, op
from sqlalchemy import text

from aco_api.db import Base
from aco_api import models  # noqa: F401

revision = "0002_full_platform_schema"
down_revision = "0001_initial"
branch_labels = None
depends_on = None

TENANT_RLS_TABLES = (
    "projects",
    "project_members",
    "environments",
    "project_settings",
    "encrypted_secrets",
    "model_connections",
    "agents",
    "agent_versions",
    "orchestrators",
    "orchestrator_versions",
    "workflows",
    "workflow_versions",
    "workflow_nodes",
    "workflow_edges",
    "tools",
    "tool_versions",
    "tool_bindings",
    "execution_policies",
    "executions",
    "execution_tasks",
    "execution_steps",
    "execution_events",
    "execution_checkpoints",
    "execution_results",
    "job_queue",
    "dead_letter_jobs",
    "transactional_outbox",
    "memory_items",
    "memory_embeddings",
    "memory_relationships",
    "agent_memories",
    "execution_feedback",
    "strategy_registry",
    "evaluation_datasets",
    "learning_experiments",
    "strategy_evaluations",
    "usage_records",
    "audit_logs",
    "webhooks",
    "webhook_deliveries",
    "notifications",
    "api_keys",
)


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind, checkfirst=True)

    if bind.dialect.name == "postgresql":
        # Enable pgvector if available on the Postgres server (single-statement calls for asyncpg).
        if context.is_offline_mode():
            bind.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        else:
            has_vector = bind.execute(
                text("SELECT 1 FROM pg_available_extensions WHERE name = 'vector'")
            ).scalar()
            if has_vector:
                bind.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        # Full-text search GIN index on memory content.
        bind.execute(text(
            "CREATE INDEX IF NOT EXISTS ix_memory_items_fts "
            "ON memory_items USING gin (to_tsvector('english', coalesce(content, '')))"
        ))
        # Apply tenant-level Row-Level Security policies when app.current_organization_id is set.
        for table in TENANT_RLS_TABLES:
            bind.execute(text(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY"))
            bind.execute(text(f"DROP POLICY IF EXISTS aco_tenant_isolation ON {table}"))
            bind.execute(text(
                f"CREATE POLICY aco_tenant_isolation ON {table} "
                "USING (current_setting('app.current_organization_id', true) IS NULL "
                "OR current_setting('app.current_organization_id', true) = '' "
                "OR organization_id = current_setting('app.current_organization_id', true)) "
                "WITH CHECK (current_setting('app.current_organization_id', true) IS NULL "
                "OR current_setting('app.current_organization_id', true) = '' "
                "OR organization_id = current_setting('app.current_organization_id', true))"
            ))


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for table in TENANT_RLS_TABLES:
            bind.execute(text(f"DROP POLICY IF EXISTS aco_tenant_isolation ON {table}"))
            bind.execute(text(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY"))
        bind.execute(text("DROP INDEX IF EXISTS ix_memory_items_fts"))
