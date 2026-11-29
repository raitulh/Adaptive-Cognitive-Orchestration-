from __future__ import annotations

from collections.abc import Callable

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from aco_api.db import get_db
from aco_api.models import AuthSession, Organization, OrganizationMember, Project, User
from aco_api.security import ROLE_RANK, current_session_and_user


async def get_session_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> tuple[AuthSession, User]:
    return await current_session_and_user(request, db)


async def get_current_user(
    pair: tuple[AuthSession, User] = Depends(get_session_user),
) -> User:
    return pair[1]


async def resolve_org_and_member(
    db: AsyncSession,
    user: User,
    session: AuthSession | None = None,
    org_id_override: str | None = None,
) -> tuple[Organization, OrganizationMember]:
    target_org_id = org_id_override or (session.active_organization_id if session else None)
    membership: OrganizationMember | None = None
    if target_org_id:
        membership = await db.scalar(select(OrganizationMember).where(
            OrganizationMember.user_id == user.id,
            OrganizationMember.organization_id == target_org_id,
        ))
    if not membership:
        membership = await db.scalar(
            select(OrganizationMember).where(OrganizationMember.user_id == user.id).order_by(OrganizationMember.created_at.asc()).limit(1)
        )
    if not membership:
        raise HTTPException(403, "User does not belong to an organization")
    organization = await db.get(Organization, membership.organization_id)
    if not organization:
        raise HTTPException(403, "Organization unavailable")
    await apply_rls_context(db, organization.id)
    return organization, membership


async def apply_rls_context(db: AsyncSession, organization_id: str) -> None:
    bind = db.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        await db.execute(
            text("SELECT set_config('app.current_organization_id', :org_id, true)"),
            {"org_id": organization_id},
        )


def assert_min_role(member: OrganizationMember, min_role: str) -> None:
    if ROLE_RANK.get(member.role, 0) < ROLE_RANK.get(min_role, 99):
        raise HTTPException(403, f"Role '{min_role}' or higher is required for this operation")


def require_org_context(min_role: str = "viewer") -> Callable:
    async def _dep(
        request: Request,
        pair: tuple[AuthSession, User] = Depends(get_session_user),
        db: AsyncSession = Depends(get_db),
    ) -> tuple[User, Organization, OrganizationMember]:
        session, user = pair
        header_org = request.headers.get("x-organization-id")
        org, member = await resolve_org_and_member(db, user, session, header_org)
        assert_min_role(member, min_role)
        return user, org, member

    return _dep


async def get_project_in_org(
    db: AsyncSession,
    org: Organization,
    project_id: str,
) -> Project:
    project = await db.scalar(
        select(Project).where(Project.id == project_id, Project.organization_id == org.id)
    )
    if not project:
        raise HTTPException(404, "Project not found")
    return project
