from __future__ import annotations

import os
from uuid import uuid4

import pytest
from aco.models import MemoryKind
from sqlalchemy import text

pytestmark = pytest.mark.skipif(
    not os.getenv("DATABASE_URL", "").startswith("postgresql+"),
    reason="Requires live PostgreSQL instance (run in CI postgres-migration job)",
)


@pytest.mark.asyncio
async def test_postgres_fts_rls_and_evolution_indexes():
    from aco_api.db import SessionLocal
    from aco_api.models import Organization
    from aco_api.services.pg_memory import PgMemoryStore

    suffix = uuid4().hex[:8]
    org_a_id = f"pg-org-a-{suffix}"
    org_b_id = f"pg-org-b-{suffix}"

    async with SessionLocal() as db:
        # Confirm 0004 evolution indexes exist on PostgreSQL
        idx_rows = (await db.execute(
            text("SELECT indexname FROM pg_indexes WHERE tablename IN ('memory_items', 'execution_tasks', 'execution_feedback')")
        )).scalars().all()
        assert "ix_memory_items_org_scope_active" in idx_rows
        assert "ix_memory_items_fts" in idx_rows
        assert "ix_execution_tasks_exec_node" in idx_rows

        db.add(Organization(id=org_a_id, name=f"PG Org A {suffix}", slug=f"pg-a-{suffix}"))
        db.add(Organization(id=org_b_id, name=f"PG Org B {suffix}", slug=f"pg-b-{suffix}"))
        await db.commit()

    try:
        async with SessionLocal() as db:
            store = PgMemoryStore(db)
            await store.add(
                scope="global",
                kind=MemoryKind.SEMANTIC,
                content="Kubernetes HorizontalPodAutoscaler scales ACO execution workers on CPU saturation.",
                tenant_id=org_a_id,
                importance=0.9,
            )
            await store.add(
                scope="global",
                kind=MemoryKind.SEMANTIC,
                content="Secret billing token for Org B tenant only.",
                tenant_id=org_b_id,
                importance=0.95,
            )
            await db.commit()

        async with SessionLocal() as db:
            # Verify PostgreSQL dialect SQL FTS + RRF returns only Tenant A's relevant item
            store_a = PgMemoryStore(db)
            hits_a = await store_a.search_with_scores(
                scope="global",
                query="Kubernetes worker autoscaler",
                tenant_id=org_a_id,
                limit=5,
            )
            assert len(hits_a) >= 1
            assert all(item.tenant_id == org_a_id for item, _ in hits_a)
            assert any("HorizontalPodAutoscaler" in item.content for item, _ in hits_a)

            # Verify PostgreSQL RLS GUC filters rows when queried via non-superuser role
            has_role = await db.scalar(text("SELECT 1 FROM pg_roles WHERE rolname = 'aco_rls_probe'"))
            if not has_role:
                await db.execute(text("CREATE ROLE aco_rls_probe NOLOGIN"))
            await db.execute(text("GRANT USAGE ON SCHEMA public TO aco_rls_probe"))
            await db.execute(text("GRANT SELECT ON memory_items TO aco_rls_probe"))
            await db.execute(text("SET LOCAL ROLE aco_rls_probe"))
            await db.execute(text("SELECT set_config('app.current_organization_id', :org_id, true)"), {"org_id": org_a_id})
            visible_orgs = (await db.execute(text("SELECT DISTINCT organization_id FROM memory_items"))).scalars().all()
            assert visible_orgs == [org_a_id]
            await db.rollback()
    finally:
        async with SessionLocal() as cleanup_db:
            await cleanup_db.execute(text("DELETE FROM organizations WHERE id IN (:a, :b)"), {"a": org_a_id, "b": org_b_id})
            await cleanup_db.commit()
