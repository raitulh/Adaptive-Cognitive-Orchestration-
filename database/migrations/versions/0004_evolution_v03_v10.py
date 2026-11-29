"""ACO v0.3-v1.0 evolution schema: scaling indexes, deduplication support, and pgvector column.

Revision ID: 0004_evolution_v03_v10
Revises: 0003_evolution_v02
"""
from __future__ import annotations

from alembic import context, op
from sqlalchemy import text

revision = "0004_evolution_v03_v10"
down_revision = "0003_evolution_v02"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()

    op.create_index(
        "ix_memory_items_org_scope_active",
        "memory_items",
        ["organization_id", "scope", "deleted_at", "archived"],
        if_not_exists=True,
    )
    op.create_index(
        "ix_execution_tasks_exec_node",
        "execution_tasks",
        ["execution_id", "node_key"],
        if_not_exists=True,
    )
    op.create_index(
        "ix_execution_feedback_org_strat",
        "execution_feedback",
        ["organization_id", "strategy", "created_at"],
        if_not_exists=True,
    )
    op.create_index(
        "ix_webhook_deliveries_retry",
        "webhook_deliveries",
        ["status_code", "attempts", "delivered_at"],
        if_not_exists=True,
    )

    if bind.dialect.name == "postgresql":
        if context.is_offline_mode():
            bind.execute(text("ALTER TABLE memory_embeddings ADD COLUMN IF NOT EXISTS embedding_vec vector"))
        else:
            has_vector = bind.execute(
                text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")
            ).scalar()
            if has_vector:
                bind.execute(text(
                    "ALTER TABLE memory_embeddings ADD COLUMN IF NOT EXISTS embedding_vec vector"
                ))


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        bind.execute(text("ALTER TABLE memory_embeddings DROP COLUMN IF EXISTS embedding_vec"))
    op.drop_index("ix_webhook_deliveries_retry", table_name="webhook_deliveries", if_exists=True)
    op.drop_index("ix_execution_feedback_org_strat", table_name="execution_feedback", if_exists=True)
    op.drop_index("ix_execution_tasks_exec_node", table_name="execution_tasks", if_exists=True)
    op.drop_index("ix_memory_items_org_scope_active", table_name="memory_items", if_exists=True)
