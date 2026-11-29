from __future__ import annotations

import re
from uuid import uuid4

from fastapi import APIRouter, Depends, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from aco_api.db import get_db
from aco_api.dependencies import get_project_in_org, require_org_context
from aco_api.models import Environment, Organization, OrganizationMember, Project, ProjectSettings, UsageRecord, User
from aco_api.schemas import ProjectCreate, ProjectSettingsUpdate, ProjectUpdate
from aco_api.services.audit import record_audit_log

router = APIRouter(prefix="/api/v1/projects", tags=["projects"])


def _slugify(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9]+", "-", value.strip().lower()).strip("-")[:140] or "project"


def _project_dict(row: Project) -> dict:
    return {
        "id": row.id,
        "organization_id": row.organization_id,
        "name": row.name,
        "slug": row.slug,
        "description": row.description,
        "environment": row.environment,
        "status": row.status,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


@router.get("")
async def list_projects(
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    rows = (await db.scalars(
        select(Project).where(Project.organization_id == org.id).order_by(Project.created_at.desc())
    )).all()
    return [_project_dict(r) for r in rows]


@router.post("", status_code=201)
async def create_project(
    payload: ProjectCreate,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("developer")),
    db: AsyncSession = Depends(get_db),
):
    user, org, _ = ctx
    project = Project(
        organization_id=org.id,
        name=payload.name,
        slug=f"{_slugify(payload.name)}-{uuid4().hex[:5]}",
        description=payload.description,
        environment=payload.environment,
    )
    db.add(project)
    await db.flush()
    db.add(ProjectSettings(organization_id=org.id, project_id=project.id))
    for env_slug, is_def in (("development", payload.environment == "development"), ("staging", payload.environment == "staging"), ("production", payload.environment == "production")):
        db.add(Environment(organization_id=org.id, project_id=project.id, name=env_slug.title(), slug=env_slug, is_default=is_def))
    await record_audit_log(
        db, organization_id=org.id, actor_user_id=user.id,
        action="project.created", resource_type="project", resource_id=project.id,
    )
    await db.commit()
    await db.refresh(project)
    return _project_dict(project)


@router.get("/{project_id}")
async def get_project(
    project_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    project = await get_project_in_org(db, org, project_id)
    return _project_dict(project)


@router.patch("/{project_id}")
async def update_project(
    project_id: str,
    payload: ProjectUpdate,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("developer")),
    db: AsyncSession = Depends(get_db),
):
    user, org, _ = ctx
    project = await get_project_in_org(db, org, project_id)
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(project, key, value)
    await record_audit_log(
        db, organization_id=org.id, actor_user_id=user.id,
        action="project.updated", resource_type="project", resource_id=project.id,
    )
    await db.commit()
    await db.refresh(project)
    return _project_dict(project)


@router.delete("/{project_id}", status_code=204)
async def delete_project(
    project_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("admin")),
    db: AsyncSession = Depends(get_db),
):
    user, org, _ = ctx
    project = await get_project_in_org(db, org, project_id)
    await record_audit_log(
        db, organization_id=org.id, actor_user_id=user.id,
        action="project.deleted", resource_type="project", resource_id=project.id,
    )
    await db.delete(project)
    await db.commit()
    return Response(status_code=204)


@router.get("/{project_id}/environments")
async def list_environments(
    project_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    await get_project_in_org(db, org, project_id)
    rows = (await db.scalars(select(Environment).where(Environment.project_id == project_id))).all()
    return [{"id": e.id, "name": e.name, "slug": e.slug, "is_default": e.is_default} for e in rows]


@router.get("/{project_id}/settings")
async def get_project_settings(
    project_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    await get_project_in_org(db, org, project_id)
    row = await db.scalar(select(ProjectSettings).where(ProjectSettings.project_id == project_id))
    if not row:
        row = ProjectSettings(organization_id=org.id, project_id=project_id)
        db.add(row)
        await db.commit()
        await db.refresh(row)
    return {
        "project_id": project_id,
        "default_model_connection_id": row.default_model_connection_id,
        "max_concurrency": row.max_concurrency,
        "budget_limit_usd": row.budget_limit_usd,
        "retention_days": row.retention_days,
        "require_approval_high_risk": row.require_approval_high_risk,
    }


@router.patch("/{project_id}/settings")
async def update_project_settings(
    project_id: str,
    payload: ProjectSettingsUpdate,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("admin")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    await get_project_in_org(db, org, project_id)
    row = await db.scalar(select(ProjectSettings).where(ProjectSettings.project_id == project_id))
    if not row:
        row = ProjectSettings(organization_id=org.id, project_id=project_id)
        db.add(row)
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(row, k, v)
    await db.commit()
    return {"message": "Project settings updated"}


@router.get("/{project_id}/usage")
async def get_project_usage(
    project_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    await get_project_in_org(db, org, project_id)
    in_tokens = await db.scalar(select(func.coalesce(func.sum(UsageRecord.input_tokens), 0)).where(UsageRecord.project_id == project_id)) or 0
    out_tokens = await db.scalar(select(func.coalesce(func.sum(UsageRecord.output_tokens), 0)).where(UsageRecord.project_id == project_id)) or 0
    cost = await db.scalar(select(func.coalesce(func.sum(UsageRecord.cost_usd), 0.0)).where(UsageRecord.project_id == project_id)) or 0.0
    return {"project_id": project_id, "input_tokens": int(in_tokens), "output_tokens": int(out_tokens), "cost_usd": round(float(cost), 6)}
