from __future__ import annotations

import re
import secrets
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aco_api.config import get_settings
from aco_api.db import get_db
from aco_api.dependencies import get_current_user, get_session_user, require_org_context, resolve_org_and_member
from aco_api.models import (
    AuthSession,
    Organization,
    OrganizationInvitation,
    OrganizationMember,
    User,
)
from aco_api.schemas import InvitationCreate, MemberRoleUpdate, OrganizationCreate, OrganizationUpdate
from aco_api.security import _aware, token_hash
from aco_api.services.audit import record_audit_log

router = APIRouter(prefix="/api/v1/organizations", tags=["organizations"])
settings = get_settings()


def _slugify(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9]+", "-", value.strip().lower()).strip("-")[:140] or "org"


@router.get("")
async def list_organizations(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    memberships = (await db.scalars(select(OrganizationMember).where(OrganizationMember.user_id == user.id))).all()
    org_ids = [m.organization_id for m in memberships]
    orgs = (await db.scalars(select(Organization).where(Organization.id.in_(org_ids)))).all() if org_ids else []
    roles = {m.organization_id: m.role for m in memberships}
    return [
        {"id": o.id, "name": o.name, "slug": o.slug, "plan_tier": o.plan_tier, "role": roles.get(o.id), "created_at": o.created_at}
        for o in orgs
    ]


@router.post("", status_code=201)
async def create_organization(
    payload: OrganizationCreate,
    pair: tuple[AuthSession, User] = Depends(get_session_user),
    db: AsyncSession = Depends(get_db),
):
    session, user = pair
    org = Organization(name=payload.name.strip(), slug=f"{_slugify(payload.name)}-{uuid4().hex[:6]}")
    db.add(org)
    await db.flush()
    db.add(OrganizationMember(organization_id=org.id, user_id=user.id, role="owner"))
    session.active_organization_id = org.id
    await record_audit_log(
        db, organization_id=org.id, actor_user_id=user.id,
        action="organization.created", resource_type="organization", resource_id=org.id,
    )
    await db.commit()
    return {"id": org.id, "name": org.name, "slug": org.slug, "created_at": org.created_at}


@router.get("/current")
async def current_organization(
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
):
    _, org, member = ctx
    return {"id": org.id, "name": org.name, "slug": org.slug, "role": member.role, "settings": org.settings, "created_at": org.created_at}


@router.get("/{org_id}")
async def get_organization(
    org_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    membership = await db.scalar(select(OrganizationMember).where(
        OrganizationMember.organization_id == org_id,
        OrganizationMember.user_id == user.id,
    ))
    if not membership:
        raise HTTPException(404, "Organization not found")
    org = await db.get(Organization, org_id)
    if not org:
        raise HTTPException(404, "Organization not found")
    return {"id": org.id, "name": org.name, "slug": org.slug, "role": membership.role, "settings": org.settings, "created_at": org.created_at}


@router.post("/{org_id}/switch")
async def switch_organization(
    org_id: str,
    pair: tuple[AuthSession, User] = Depends(get_session_user),
    db: AsyncSession = Depends(get_db),
):
    session, user = pair
    membership = await db.scalar(select(OrganizationMember).where(
        OrganizationMember.organization_id == org_id,
        OrganizationMember.user_id == user.id,
    ))
    if not membership:
        raise HTTPException(403, "Not a member of this organization")
    session.active_organization_id = org_id
    await db.commit()
    org, _ = await resolve_org_and_member(db, user, session, org_id)
    return {"id": org.id, "name": org.name, "slug": org.slug, "role": membership.role}


@router.patch("/{org_id}")
async def update_organization(
    org_id: str,
    payload: OrganizationUpdate,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("admin")),
    db: AsyncSession = Depends(get_db),
):
    user, org, _ = ctx
    if org.id != org_id:
        raise HTTPException(403, "Switch to the target organization before updating it")
    if payload.name is not None:
        org.name = payload.name.strip()
    if payload.settings is not None:
        org.settings = payload.settings
    await record_audit_log(
        db, organization_id=org.id, actor_user_id=user.id,
        action="organization.updated", resource_type="organization", resource_id=org.id,
    )
    await db.commit()
    return {"id": org.id, "name": org.name, "slug": org.slug, "settings": org.settings}


@router.get("/{org_id}/members")
async def list_members(
    org_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    if org.id != org_id:
        raise HTTPException(404, "Organization not found")
    rows = (await db.scalars(select(OrganizationMember).where(OrganizationMember.organization_id == org_id))).all()
    user_ids = [r.user_id for r in rows]
    users = (await db.scalars(select(User).where(User.id.in_(user_ids)))).all() if user_ids else []
    user_map = {u.id: u for u in users}
    return [
        {
            "id": r.id,
            "user_id": r.user_id,
            "email": user_map[r.user_id].email if r.user_id in user_map else "",
            "full_name": user_map[r.user_id].full_name if r.user_id in user_map else "",
            "role": r.role,
            "created_at": r.created_at,
        }
        for r in rows
    ]


@router.patch("/{org_id}/members/{member_id}")
async def update_member_role(
    org_id: str,
    member_id: str,
    payload: MemberRoleUpdate,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("admin")),
    db: AsyncSession = Depends(get_db),
):
    actor, org, actor_member = ctx
    if org.id != org_id:
        raise HTTPException(404, "Organization not found")
    target = await db.scalar(select(OrganizationMember).where(
        OrganizationMember.id == member_id, OrganizationMember.organization_id == org_id
    ))
    if not target:
        raise HTTPException(404, "Member not found")
    if payload.role == "owner" and actor_member.role != "owner":
        raise HTTPException(403, "Only an owner can promote another owner")
    target.role = payload.role
    await record_audit_log(
        db, organization_id=org.id, actor_user_id=actor.id,
        action="member.role_updated", resource_type="organization_member", resource_id=target.id,
        metadata={"role": payload.role},
    )
    await db.commit()
    return {"id": target.id, "role": target.role}


@router.delete("/{org_id}/members/{member_id}", status_code=204)
async def remove_member(
    org_id: str,
    member_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("admin")),
    db: AsyncSession = Depends(get_db),
):
    actor, org, _ = ctx
    if org.id != org_id:
        raise HTTPException(404, "Organization not found")
    target = await db.scalar(select(OrganizationMember).where(
        OrganizationMember.id == member_id, OrganizationMember.organization_id == org_id
    ))
    if not target:
        raise HTTPException(404, "Member not found")
    if target.user_id == actor.id and target.role == "owner":
        raise HTTPException(400, "Organization owner cannot remove themselves")
    await db.delete(target)
    await db.commit()


@router.get("/{org_id}/invitations")
async def list_invitations(
    org_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("admin")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    if org.id != org_id:
        raise HTTPException(404, "Organization not found")
    rows = (await db.scalars(
        select(OrganizationInvitation).where(OrganizationInvitation.organization_id == org_id).order_by(OrganizationInvitation.created_at.desc())
    )).all()
    return [
        {"id": i.id, "email": i.email, "role": i.role, "expires_at": i.expires_at, "accepted_at": i.accepted_at, "created_at": i.created_at}
        for i in rows
    ]


@router.post("/{org_id}/invitations", status_code=201)
async def create_invitation(
    org_id: str,
    payload: InvitationCreate,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("admin")),
    db: AsyncSession = Depends(get_db),
):
    actor, org, _ = ctx
    if org.id != org_id:
        raise HTTPException(404, "Organization not found")
    raw = secrets.token_urlsafe(32)
    invite = OrganizationInvitation(
        organization_id=org.id,
        email=str(payload.email).lower(),
        role=payload.role,
        token_hash=token_hash(raw),
        invited_by=actor.id,
        expires_at=datetime.now(timezone.utc) + timedelta(days=7),
    )
    db.add(invite)
    await record_audit_log(
        db, organization_id=org.id, actor_user_id=actor.id,
        action="organization.invited", resource_type="invitation", resource_id=invite.id,
        metadata={"email": invite.email, "role": invite.role},
    )
    await db.commit()
    out = {"id": invite.id, "email": invite.email, "role": invite.role, "expires_at": invite.expires_at}
    if settings.app_env != "production":
        out["development_token"] = raw
    return out


@router.post("/invitations/accept")
async def accept_invitation(
    payload: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    raw = str(payload.get("token", ""))
    invite = await db.scalar(select(OrganizationInvitation).where(OrganizationInvitation.token_hash == token_hash(raw)))
    now = datetime.now(timezone.utc)
    if not invite or invite.accepted_at or _aware(invite.expires_at) <= now:
        raise HTTPException(400, "Invitation is invalid or expired")
    if invite.email != user.email.lower():
        raise HTTPException(403, "Invitation email does not match the signed-in account")
    existing = await db.scalar(select(OrganizationMember).where(
        OrganizationMember.organization_id == invite.organization_id,
        OrganizationMember.user_id == user.id,
    ))
    if not existing:
        db.add(OrganizationMember(
            organization_id=invite.organization_id,
            user_id=user.id,
            role=invite.role,
            invited_by=invite.invited_by,
        ))
    invite.accepted_at = now
    await db.commit()
    return {"message": "Invitation accepted", "organization_id": invite.organization_id}
