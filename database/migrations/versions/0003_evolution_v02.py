"""ACO v0.2 evolution schema: fencing tokens, leases, topologies, policy versions, memory versions/logs, and benchmark reports.

Revision ID: 0003_evolution_v02
Revises: 0002_full_platform_schema
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect, text

from aco_api import models  # noqa: F401
from aco_api.db import Base

revision = "0003_evolution_v02"
down_revision = "0002_full_platform_schema"
branch_labels = None
depends_on = None

TENANT_RLS_NEW_TABLES = (
    "execution_leases",
    "orchestrator_relationships",
    "orchestration_topologies",
    "delegation_records",
    "coordination_events",
    "memory_versions",
    "memory_access_logs",
    "strategy_versions",
    "learning_policies",
    "learning_policy_versions",
    "evaluation_cases",
    "evaluation_runs",
    "benchmark_reports",
)


def _add_column_if_missing(table: str, column: sa.Column[object]) -> None:
    bind = op.get_bind()
    try:
        cols = {c["name"] for c in inspect(bind).get_columns(table)}
        if column.name not in cols:
            op.add_column(table, column)
    except Exception:
        # Offline SQL generation (--sql) cannot inspect live metadata
        op.add_column(table, column)


def upgrade() -> None:
    bind = op.get_bind()
    _add_column_if_missing("executions", sa.Column("version", sa.Integer(), nullable=False, server_default="1"))
    _add_column_if_missing("executions", sa.Column("fencing_token", sa.Integer(), nullable=False, server_default="0"))
    _add_column_if_missing("execution_tasks", sa.Column("priority", sa.Integer(), nullable=False, server_default="0"))
    _add_column_if_missing("execution_tasks", sa.Column("fencing_token", sa.Integer(), nullable=False, server_default="0"))
    _add_column_if_missing("execution_tasks", sa.Column("checkpoint_id", sa.String(36), nullable=True))
    _add_column_if_missing("execution_checkpoints", sa.Column("schema_version", sa.Integer(), nullable=False, server_default="2"))
    _add_column_if_missing(
        "execution_checkpoints",
        sa.Column("checkpoint_type", sa.String(32), nullable=False, server_default="workflow"),
    )
    _add_column_if_missing("execution_checkpoints", sa.Column("failed_nodes", sa.JSON(), nullable=True))
    _add_column_if_missing("execution_checkpoints", sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True))
    _add_column_if_missing("memory_items", sa.Column("archived", sa.Boolean(), nullable=False, server_default=sa.false()))

    Base.metadata.create_all(bind=bind, checkfirst=True)

    if bind.dialect.name == "postgresql":
        for table in TENANT_RLS_NEW_TABLES:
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
        for table in TENANT_RLS_NEW_TABLES:
            bind.execute(text(f"DROP POLICY IF EXISTS aco_tenant_isolation ON {table}"))
            bind.execute(text(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY"))
    for table in reversed(TENANT_RLS_NEW_TABLES):
        op.drop_table(table)
