import os

# Configure the module-level async engine before importing the API application.
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///./test_aco_control_plane.db"
os.environ["APP_ENV"] = "testing"
os.environ["REQUIRE_EMAIL_VERIFICATION"] = "true"
os.environ["SECRET_KEY"] = "test-secret-key-that-is-long-enough-for-local-tests"
os.environ["CORS_ORIGINS"] = "http://test"

import pytest

pytest.importorskip("aiosqlite")
from aco_api import models  # noqa: F401
from aco_api.db import Base, engine
from aco_api.main import app
from httpx import ASGITransport, AsyncClient


@pytest.mark.asyncio
async def test_signup_verify_project_agent_orchestrator_and_api_key_flow():
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
        await connection.run_sync(Base.metadata.create_all)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        register = await client.post("/api/v1/auth/register", json={
            "email": "builder@example.com",
            "full_name": "ACO Builder",
            "password": "a-long-test-password-123",
        })
        assert register.status_code == 201, register.text
        verify_token = register.json()["verification_token"]
        verify = await client.post("/api/v1/auth/verify-email", json={"token": verify_token})
        assert verify.status_code == 200, verify.text

        csrf = client.cookies.get("aco_csrf")
        headers = {"X-CSRF-Token": csrf}
        project = await client.post("/api/v1/projects", headers=headers, json={
            "name": "Research Lab", "description": "Integration test project", "environment": "development",
        })
        assert project.status_code == 201, project.text
        project_id = project.json()["id"]

        agent = await client.post(f"/api/v1/projects/{project_id}/agents", headers=headers, json={
            "name": "researcher", "role": "Research specialist", "config": {"provider": "mock", "model": "mock-model"},
        })
        assert agent.status_code == 201, agent.text
        agent_id = agent.json()["id"]

        orchestrator = await client.post(f"/api/v1/projects/{project_id}/orchestrators", headers=headers, json={
            "name": "research-team", "strategy": "adaptive", "config": {"agent_ids": [agent_id]},
        })
        assert orchestrator.status_code == 201, orchestrator.text

        queued = await client.post("/api/v1/executions", headers=headers, json={
            "project_id": project_id,
            "orchestrator_id": orchestrator.json()["id"],
            "input": "Summarize the purpose of a task DAG",
        })
        assert queued.status_code == 202, queued.text
        assert queued.json()["status"] == "queued"

        key = await client.post("/api/v1/api-keys", headers=headers, json={
            "project_id": project_id,
            "name": "integration key",
            "scopes": ["executions:read", "executions:write"],
        })
        assert key.status_code == 201, key.text
        raw_key = key.json()["key"]
        sdk_execution = await client.post("/api/v1/sdk/executions", headers={
            "Authorization": f"Bearer {raw_key}",
        }, json={"orchestrator_id": orchestrator.json()["id"], "input": "Run through project SDK"})
        assert sdk_execution.status_code == 202, sdk_execution.text

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
    await engine.dispose()
