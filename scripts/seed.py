from __future__ import annotations

import asyncio

from aco_api.db import Base, SessionLocal, engine
from aco_api.models import (
    AgentRecord,
    OrchestratorRecord,
    Organization,
    OrganizationMember,
    Project,
    ProjectSettings,
    User,
    UserProfile,
    WorkflowRecord,
)
from aco_api.security import hash_password
from sqlalchemy import select


async def seed() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with SessionLocal() as db:
        email = "demo@aco.example"
        user = await db.scalar(select(User).where(User.email == email))
        if user:
            print("Demo data already seeded.")
            return

        user = User(
            email=email,
            full_name="ACO Demo Builder",
            password_hash=hash_password("aco-demo-password-123"),
            is_verified=True,
        )
        db.add(user)
        await db.flush()
        db.add(UserProfile(user_id=user.id, display_name=user.full_name))

        org = Organization(name="ACO Demo Lab", slug="aco-demo-lab")
        db.add(org)
        await db.flush()
        db.add(OrganizationMember(organization_id=org.id, user_id=user.id, role="owner"))

        project = Project(
            organization_id=org.id,
            name="Core Orchestration",
            slug="core-orchestration",
            description="Deterministic local demo workspace",
            environment="development",
        )
        db.add(project)
        await db.flush()
        db.add(ProjectSettings(organization_id=org.id, project_id=project.id))

        researcher = AgentRecord(
            organization_id=org.id,
            project_id=project.id,
            name="researcher",
            role="Research specialist",
            config={"provider": "mock", "model": "mock-model", "allowed_tools": ["calculator"], "permissions": ["tool:execute"]},
        )
        developer = AgentRecord(
            organization_id=org.id,
            project_id=project.id,
            name="developer",
            role="Software engineer",
            config={"provider": "mock", "model": "mock-model", "allowed_tools": ["json_processor"], "permissions": ["tool:execute"]},
        )
        db.add_all([researcher, developer])
        await db.flush()

        orch = OrchestratorRecord(
            organization_id=org.id,
            project_id=project.id,
            name="development-team",
            strategy="adaptive",
            config={"agent_ids": [researcher.id, developer.id], "max_concurrency": 4, "adaptive": True},
        )
        db.add(orch)

        wf = WorkflowRecord(
            organization_id=org.id,
            project_id=project.id,
            name="Research and Implementation DAG",
            definition={
                "nodes": [
                    {"id": "research", "name": "Research", "node_type": "agent", "description": "Gather constraints", "agent_id": researcher.id, "depends_on": []},
                    {"id": "implement", "name": "Implement", "node_type": "agent", "description": "Design solution", "agent_id": developer.id, "depends_on": ["research"]},
                ],
                "max_concurrency": 4,
            },
        )
        db.add(wf)
        await db.commit()
        print("Seeded demo user demo@aco.example / aco-demo-password-123")


if __name__ == "__main__":
    asyncio.run(seed())
