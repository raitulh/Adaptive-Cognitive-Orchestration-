import os

os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///./test_aco_full_platform.db"
os.environ["APP_ENV"] = "testing"
os.environ["REQUIRE_EMAIL_VERIFICATION"] = "true"
os.environ["SECRET_KEY"] = "test-secret-key-that-is-long-enough-for-local-tests"
os.environ["CORS_ORIGINS"] = "http://test"

import pytest

pytest.importorskip("aiosqlite")
from aco_api import models  # noqa: F401
from aco_api.db import Base, SessionLocal, engine
from aco_api.main import app
from aco_scheduler.main import run_scheduler_tick
from aco_worker.main import claim_one, process_execution
from httpx import ASGITransport, AsyncClient


@pytest.mark.asyncio
async def test_full_platform_lifecycle_worker_and_tenant_isolation():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client_a, AsyncClient(
        transport=transport, base_url="http://test"
    ) as client_b:
        # 1. Register & verify Tenant A (owner)
        reg_a = await client_a.post("/api/v1/auth/register", json={
            "email": "alice@org-a.example",
            "full_name": "Alice Owner",
            "password": "alice-secure-password-123",
            "confirm_password": "alice-secure-password-123",
        })
        assert reg_a.status_code == 201, reg_a.text
        await client_a.post("/api/v1/auth/verify-email", json={"token": reg_a.json()["verification_token"]})
        headers_a = {"X-CSRF-Token": client_a.cookies.get("aco_csrf")}

        # Refresh token rotation works cleanly
        ref = await client_a.post("/api/v1/auth/refresh", headers=headers_a)
        assert ref.status_code == 200, ref.text
        headers_a = {"X-CSRF-Token": client_a.cookies.get("aco_csrf")}

        # Register & verify Tenant B (isolated org)
        reg_b = await client_b.post("/api/v1/auth/register", json={
            "email": "bob@org-b.example",
            "full_name": "Bob Tenant",
            "password": "bob-secure-password-123",
        })
        assert reg_b.status_code == 201
        await client_b.post("/api/v1/auth/verify-email", json={"token": reg_b.json()["verification_token"]})
        headers_b = {"X-CSRF-Token": client_b.cookies.get("aco_csrf")}

        # 2. Tenant A creates Project, Agents, Orchestrator, Model Connection (encrypted secret never exposed!), Memory, Tool, Workflow
        proj = await client_a.post("/api/v1/projects", headers=headers_a, json={
            "name": "Alpha Runtime", "description": "Core project", "environment": "development",
        })
        assert proj.status_code == 201
        project_id = proj.json()["id"]

        # Tenant B CANNOT access Tenant A's project
        assert (await client_b.get(f"/api/v1/projects/{project_id}")).status_code == 404

        a1 = await client_a.post(f"/api/v1/projects/{project_id}/agents", headers=headers_a, json={
            "name": "researcher",
            "role": "Researcher",
            "config": {"provider": "mock", "model": "mock-model", "allowed_tools": ["calculator"]},
        })
        assert a1.status_code == 201
        agent_id = a1.json()["id"]

        # Live agent test endpoint
        agent_test = await client_a.post(f"/api/v1/agents/{agent_id}/test", headers=headers_a, json={"input": "Test prompt"})
        assert agent_test.status_code == 200
        assert "Completed task" in agent_test.json()["output"]

        orch = await client_a.post(f"/api/v1/projects/{project_id}/orchestrators", headers=headers_a, json={
            "name": "alpha-team", "strategy": "adaptive", "config": {"agent_ids": [agent_id]},
        })
        assert orch.status_code == 201
        orch_id = orch.json()["id"]

        # Encrypted model connection never returns api_key
        conn_resp = await client_a.post("/api/v1/models/connections", headers=headers_a, json={
            "project_id": project_id,
            "name": "Secret OpenAI",
            "provider": "openai",
            "model": "gpt-4o-mini",
            "api_key": "sk-super-secret-value-never-return",
        })
        assert conn_resp.status_code == 201
        assert "sk-super-secret" not in conn_resp.text
        assert conn_resp.json()["has_credentials"] is True

        # Memory + cross-tenant isolation check
        mem = await client_a.post("/api/v1/memory", headers=headers_a, json={
            "project_id": project_id,
            "scope": "alpha",
            "memory_type": "semantic",
            "content": "Confidential Tenant A architecture note",
            "importance": 0.9,
        })
        assert mem.status_code == 201
        search_a = await client_a.post("/api/v1/memory/search", headers=headers_a, json={"query": "Confidential Tenant A"})
        assert len(search_a.json()) == 1
        search_b = await client_b.post("/api/v1/memory/search", headers=headers_b, json={"query": "Confidential Tenant A"})
        assert len(search_b.json()) == 0

        # 3. Queue orchestrator execution and run actual Worker + Scheduler
        ex = await client_a.post("/api/v1/executions", headers=headers_a, json={
            "project_id": project_id,
            "orchestrator_id": orch_id,
            "input": "Evaluate adaptive DAG execution",
        })
        assert ex.status_code == 202
        exec_id = ex.json()["id"]

        claimed_id = await claim_one()
        assert claimed_id == exec_id
        await process_execution(claimed_id)

        detail = await client_a.get(f"/api/v1/executions/{exec_id}")
        assert detail.status_code == 200
        assert detail.json()["status"] == "completed"
        assert len(detail.json()["tasks"]) >= 1
        assert len(detail.json()["checkpoints"]) >= 1
        assert detail.json()["evaluation"]["passed"] is True

        # 4. Persisted Workflow with Human Approval Gate -> Pause -> Approve -> Resume -> Complete
        wf = await client_a.post(f"/api/v1/projects/{project_id}/workflows", headers=headers_a, json={
            "name": "Approval Workflow",
            "definition": {
                "nodes": [
                    {"id": "step1", "name": "Draft", "node_type": "agent", "description": "Draft output", "agent_id": agent_id, "depends_on": []},
                    {"id": "gate", "name": "Approve", "node_type": "human_approval", "description": "Sign off", "depends_on": ["step1"]},
                    {"id": "step2", "name": "Publish", "node_type": "agent", "description": "Finalize", "agent_id": agent_id, "depends_on": ["gate"]},
                ],
                "max_concurrency": 2,
            },
        })
        assert wf.status_code == 201
        wf_id = wf.json()["id"]
        val = await client_a.post(f"/api/v1/workflows/{wf_id}/validate", headers=headers_a)
        assert val.json()["valid"] is True

        wf_exec = await client_a.post(f"/api/v1/workflows/{wf_id}/execute", headers=headers_a, json={"input": "Run approval graph"})
        assert wf_exec.status_code == 202
        wf_exec_id = wf_exec.json()["id"]

        assert await claim_one() == wf_exec_id
        await process_execution(wf_exec_id)
        paused = await client_a.get(f"/api/v1/executions/{wf_exec_id}")
        assert paused.json()["status"] == "waiting_approval"

        approved = await client_a.post(f"/api/v1/executions/{wf_exec_id}/approve", headers=headers_a, json={"node_id": "gate", "approved": True})
        assert approved.status_code == 200
        assert approved.json()["status"] == "queued"

        assert await claim_one() == wf_exec_id
        await process_execution(wf_exec_id)
        resumed = await client_a.get(f"/api/v1/executions/{wf_exec_id}")
        assert resumed.json()["status"] == "completed"

        # 5. Scheduler outbox tick, Evaluations, Analytics, API Key Rotation, Audit Logs, Metrics
        tick_stats = await run_scheduler_tick()
        assert tick_stats["relayed"] >= 1

        ev = await client_a.post("/api/v1/evaluations/run", headers=headers_a, json={
            "project_id": project_id,
            "name": "Baseline vs Adaptive",
            "baseline_strategy": "sequential",
            "candidate_strategy": "adaptive",
            "cases": [{"id": "c1", "task": "Summarize architecture", "agent_count": 2}],
        })
        assert ev.status_code == 201

        bench = await client_a.post("/api/v1/benchmarks/run", headers=headers_a, json={
            "project_id": project_id,
            "name": "RQ Suite",
            "strategies": ["sequential", "adaptive"],
            "repetitions": 1,
        })
        assert bench.status_code == 201
        assert "rq3_memory" in bench.json()["report"]["research_questions"]

        topo = await client_a.get(f"/api/v1/projects/{project_id}/topologies")
        assert topo.status_code == 200
        assert len(topo.json()["live_graph"]["nodes"]) >= 2

        replay = await client_a.post(f"/api/v1/executions/{exec_id}/replay", headers=headers_a)
        assert replay.status_code == 202
        replay_id = replay.json()["id"]
        assert replay.json()["version"] == 1

        claimed_replay = await claim_one()
        assert claimed_replay == replay_id
        await process_execution(replay_id)
        replay_detail = await client_a.get(f"/api/v1/executions/{replay_id}")
        assert replay_detail.json()["status"] == "completed", replay_detail.json()

        # Verify PgMemoryStore persisted execution memory across restart/queries
        me_a = await client_a.get("/api/v1/auth/me")
        assert me_a.status_code == 200
        org_id_a = me_a.json()["organization"]["id"]
        async with SessionLocal() as mem_db:
            from aco.models import MemoryKind
            from aco_api.services.pg_memory import PgMemoryStore

            pg_mem = PgMemoryStore(mem_db, project_id=project_id)
            m_added = await pg_mem.add(
                scope="platform-v02",
                kind=MemoryKind.SEMANTIC,
                content="Durable PostgreSQL PgMemoryStore retains memory versions and access logs",
                tenant_id=org_id_a,
            )
            await mem_db.commit()
            found_mem = await pg_mem.search(
                scope="platform-v02",
                query="Durable PostgreSQL PgMemoryStore",
                tenant_id=org_id_a,
            )
            assert any(item.id == m_added.id for item in found_mem)

        lreport = await client_a.get("/api/v1/learning/report")
        assert lreport.status_code == 200
        assert lreport.json()["feedback_count"] >= 2

        analytics = await client_a.get("/api/v1/analytics/overview")
        assert analytics.status_code == 200
        assert analytics.json()["completed"] >= 3

        key1 = await client_a.post("/api/v1/api-keys", headers=headers_a, json={"project_id": project_id, "name": "k1"})
        assert key1.status_code == 201
        rot = await client_a.post(f"/api/v1/api-keys/{key1.json()['id']}/rotate", headers=headers_a)
        assert rot.status_code == 201
        assert (await client_a.get("/api/v1/sdk/executions", headers={"Authorization": f"Bearer {key1.json()['key']}"})).status_code == 401
        assert (await client_a.get("/api/v1/sdk/executions", headers={"Authorization": f"Bearer {rot.json()['key']}"})).status_code == 200
        assert (await client_a.get("/api/v1/sdk/strategies", headers={"Authorization": f"Bearer {rot.json()['key']}"})).status_code == 200

        assert (await client_a.get("/metrics")).status_code == 200

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()
