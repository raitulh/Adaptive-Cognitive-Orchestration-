from __future__ import annotations

import re
import secrets
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aco_api.config import get_settings
from aco_api.db import get_db
from aco_api.dependencies import get_session_user, resolve_org_and_member
from aco_api.mailer import send_email
from aco_api.models import (
    AuthSession,
    EmailVerificationToken,
    Organization,
    OrganizationMember,
    PasswordResetToken,
    RefreshToken,
    User,
    UserProfile,
)
from aco_api.schemas import AuthOut, LoginIn, ProfileUpdate, RegisterIn, UserOut
from aco_api.security import (
    _aware,
    clear_auth_cookies,
    create_cookie_session,
    create_session,
    decrypt_secret,
    encrypt_secret,
    generate_totp_secret,
    hash_password,
    token_hash,
    totp_provisioning_uri,
    verify_password,
    verify_totp_code,
)
from aco_api.services.audit import record_audit_log

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
settings = get_settings()


def _slugify(value: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", value.strip().lower()).strip("-")
    return cleaned[:140] or "workspace"


@router.post("/register", response_model=AuthOut, status_code=201)
async def register(
    payload: RegisterIn,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    if payload.confirm_password is not None and payload.confirm_password != payload.password:
        raise HTTPException(422, "Passwords do not match")
    if not payload.accept_terms:
        raise HTTPException(422, "You must accept the terms of service")
    email = str(payload.email).lower()
    existing = await db.scalar(select(User).where(User.email == email))
    if existing:
        raise HTTPException(409, "An account with this email already exists")

    user = User(email=email, full_name=payload.full_name.strip(), password_hash=hash_password(payload.password))
    db.add(user)
    await db.flush()
    db.add(UserProfile(user_id=user.id, display_name=user.full_name))

    org = Organization(
        name=f"{payload.full_name.strip()}'s workspace",
        slug=f"{_slugify(payload.full_name)}-{uuid4().hex[:6]}",
    )
    db.add(org)
    await db.flush()
    db.add(OrganizationMember(organization_id=org.id, user_id=user.id, role="owner"))

    verification_token: str | None = None
    if settings.require_email_verification:
        verification_token = secrets.token_urlsafe(36)
        db.add(EmailVerificationToken(
            user_id=user.id,
            token_hash=token_hash(verification_token),
            expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
        ))
        verify_url = f"{settings.frontend_url}/verify-email?token={verification_token}"
        if settings.smtp_host:
            await send_email(user.email, "Verify your ACO account", f"Verify your account: {verify_url}")
        elif settings.is_production:
            await db.rollback()
            raise HTTPException(503, "Email delivery is not configured")
    else:
        user.is_verified = True
        await create_session(
            db,
            user,
            response,
            organization_id=org.id,
            ip_address=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
        )

    await record_audit_log(
        db,
        organization_id=org.id,
        actor_user_id=user.id,
        action="user.registered",
        resource_type="user",
        resource_id=user.id,
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    return AuthOut(
        user=UserOut.model_validate(user),
        organization_id=org.id,
        message="Account created. Verify your email to sign in." if settings.require_email_verification else "Account created.",
        verification_token=verification_token if settings.app_env != "production" else None,
    )


@router.post("/verify-email")
async def verify_email(
    payload: dict,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    raw = str(payload.get("token", ""))
    token = await db.scalar(select(EmailVerificationToken).where(
        EmailVerificationToken.token_hash == token_hash(raw)
    ))
    now = datetime.now(timezone.utc)
    if not token or token.consumed_at or _aware(token.expires_at) <= now:
        raise HTTPException(400, "Verification token is invalid or expired")
    user = await db.get(User, token.user_id)
    if not user:
        raise HTTPException(400, "Account no longer exists")
    user.is_verified = True
    token.consumed_at = now
    org, _ = await resolve_org_and_member(db, user)
    await create_session(
        db,
        user,
        response,
        organization_id=org.id,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    await db.commit()
    return {"message": "Email verified", "user": UserOut.model_validate(user)}


@router.post("/login", response_model=AuthOut)
async def login(
    payload: LoginIn,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    user = await db.scalar(select(User).where(User.email == str(payload.email).lower()))
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(401, "Invalid email or password")
    if not user.is_active:
        raise HTTPException(403, "Account is disabled")
    if settings.require_email_verification and not user.is_verified:
        raise HTTPException(403, "Please verify your email before signing in")
    if user.mfa_enabled:
        if not payload.mfa_code:
            raise HTTPException(403, "MFA code required")
        secret_b32 = decrypt_secret(user.mfa_secret_encrypted or "")
        if not verify_totp_code(secret_b32, payload.mfa_code):
            raise HTTPException(401, "Invalid MFA code")

    org, _ = await resolve_org_and_member(db, user)
    user.last_login_at = datetime.now(timezone.utc)
    await create_session(
        db,
        user,
        response,
        organization_id=org.id,
        remember_me=payload.remember_me,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    await record_audit_log(
        db,
        organization_id=org.id,
        actor_user_id=user.id,
        action="user.login",
        resource_type="user",
        resource_id=user.id,
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    return AuthOut(user=UserOut.model_validate(user), organization_id=org.id, message="Signed in successfully")


@router.post("/refresh")
async def refresh_session(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    raw_refresh = request.cookies.get(settings.refresh_cookie_name)
    if not raw_refresh:
        raise HTTPException(401, "Refresh token missing")
    row = await db.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash(raw_refresh)))
    now = datetime.now(timezone.utc)
    if not row or row.revoked_at is not None or _aware(row.expires_at) <= now:
        raise HTTPException(401, "Refresh token invalid or expired")
    if row.rotated_at is not None:
        # Refresh token reuse detected: revoke the entire family
        family_rows = (await db.scalars(select(RefreshToken).where(RefreshToken.family_id == row.family_id))).all()
        for item in family_rows:
            item.revoked_at = now
        sess = await db.get(AuthSession, row.session_id)
        if sess:
            sess.revoked_at = now
        await db.commit()
        clear_auth_cookies(response)
        raise HTTPException(401, "Refresh token reuse detected; session revoked")

    session = await db.get(AuthSession, row.session_id)
    user = await db.get(User, row.user_id)
    if not session or session.revoked_at is not None or not user or not user.is_active:
        raise HTTPException(401, "Session no longer valid")

    row.rotated_at = now
    new_session_raw = secrets.token_urlsafe(48)
    new_refresh_raw = secrets.token_urlsafe(48)
    new_csrf = secrets.token_urlsafe(24)
    new_exp = now + timedelta(hours=settings.session_ttl_hours)
    new_ref_exp = now + timedelta(days=settings.refresh_ttl_days)
    session.token_hash = token_hash(new_session_raw)
    session.expires_at = new_exp
    db.add(RefreshToken(
        session_id=session.id,
        user_id=user.id,
        family_id=row.family_id,
        token_hash=token_hash(new_refresh_raw),
        expires_at=new_ref_exp,
    ))
    await db.commit()
    create_cookie_session(response, new_session_raw, new_refresh_raw, new_csrf, new_exp, new_ref_exp)
    return {"message": "Session refreshed"}


@router.post("/logout")
async def logout(request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    raw = request.cookies.get(settings.session_cookie_name)
    if raw:
        session = await db.scalar(select(AuthSession).where(AuthSession.token_hash == token_hash(raw)))
        if session:
            now = datetime.now(timezone.utc)
            session.revoked_at = now
            tokens = (await db.scalars(select(RefreshToken).where(RefreshToken.session_id == session.id))).all()
            for t in tokens:
                t.revoked_at = now
            await db.commit()
    clear_auth_cookies(response)
    return {"message": "Signed out"}


@router.post("/logout-all")
async def logout_all(
    response: Response,
    pair: tuple[AuthSession, User] = Depends(get_session_user),
    db: AsyncSession = Depends(get_db),
):
    _, user = pair
    now = datetime.now(timezone.utc)
    sessions = (await db.scalars(
        select(AuthSession).where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
    )).all()
    for sess in sessions:
        sess.revoked_at = now
    tokens = (await db.scalars(
        select(RefreshToken).where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
    )).all()
    for tok in tokens:
        tok.revoked_at = now
    await db.commit()
    clear_auth_cookies(response)
    return {"message": "Signed out from all devices"}


@router.get("/me")
async def me(
    request: Request,
    pair: tuple[AuthSession, User] = Depends(get_session_user),
    db: AsyncSession = Depends(get_db),
):
    session, user = pair
    header_org = request.headers.get("x-organization-id")
    org, membership = await resolve_org_and_member(db, user, session, header_org)
    profile = await db.scalar(select(UserProfile).where(UserProfile.user_id == user.id))
    all_memberships = (await db.scalars(select(OrganizationMember).where(OrganizationMember.user_id == user.id))).all()
    org_ids = [m.organization_id for m in all_memberships]
    orgs = (await db.scalars(select(Organization).where(Organization.id.in_(org_ids)))).all() if org_ids else []
    role_by_org = {m.organization_id: m.role for m in all_memberships}
    return {
        "user": UserOut.model_validate(user),
        "profile": {
            "display_name": profile.display_name if profile else user.full_name,
            "timezone_name": profile.timezone_name if profile else "UTC",
            "bio": profile.bio if profile else "",
        },
        "organization": {"id": org.id, "name": org.name, "slug": org.slug},
        "organizations": [
            {"id": o.id, "name": o.name, "slug": o.slug, "role": role_by_org.get(o.id, "viewer")}
            for o in orgs
        ],
        "role": membership.role,
    }


@router.patch("/profile")
async def update_profile(
    payload: ProfileUpdate,
    pair: tuple[AuthSession, User] = Depends(get_session_user),
    db: AsyncSession = Depends(get_db),
):
    _, user = pair
    profile = await db.scalar(select(UserProfile).where(UserProfile.user_id == user.id))
    if not profile:
        profile = UserProfile(user_id=user.id, display_name=user.full_name)
        db.add(profile)
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    if payload.display_name is not None:
        profile.display_name = payload.display_name.strip()
    if payload.timezone_name is not None:
        profile.timezone_name = payload.timezone_name.strip()
    if payload.bio is not None:
        profile.bio = payload.bio.strip()
    await db.commit()
    return {"message": "Profile updated", "user": UserOut.model_validate(user)}


@router.post("/mfa/setup")
async def setup_mfa(
    pair: tuple[AuthSession, User] = Depends(get_session_user),
    db: AsyncSession = Depends(get_db),
):
    _, user = pair
    secret = generate_totp_secret()
    user.mfa_secret_encrypted = encrypt_secret(secret)
    await db.commit()
    return {
        "secret": secret,
        "provisioning_uri": totp_provisioning_uri(secret, user.email),
    }


@router.post("/mfa/enable")
async def enable_mfa(
    payload: dict,
    pair: tuple[AuthSession, User] = Depends(get_session_user),
    db: AsyncSession = Depends(get_db),
):
    _, user = pair
    code = str(payload.get("code", ""))
    if not user.mfa_secret_encrypted:
        raise HTTPException(400, "Call /mfa/setup before enabling MFA")
    secret = decrypt_secret(user.mfa_secret_encrypted)
    if not verify_totp_code(secret, code):
        raise HTTPException(400, "Invalid TOTP verification code")
    user.mfa_enabled = True
    await db.commit()
    return {"message": "MFA enabled", "mfa_enabled": True}


@router.post("/mfa/disable")
async def disable_mfa(
    pair: tuple[AuthSession, User] = Depends(get_session_user),
    db: AsyncSession = Depends(get_db),
):
    _, user = pair
    user.mfa_enabled = False
    user.mfa_secret_encrypted = None
    await db.commit()
    return {"message": "MFA disabled", "mfa_enabled": False}


@router.post("/forgot-password")
async def forgot_password(payload: dict, db: AsyncSession = Depends(get_db)):
    email = str(payload.get("email", "")).lower()
    user = await db.scalar(select(User).where(User.email == email))
    response: dict[str, str] = {
        "message": "If that account exists, password reset instructions have been sent."
    }
    if user:
        raw = secrets.token_urlsafe(36)
        db.add(PasswordResetToken(
            user_id=user.id,
            token_hash=token_hash(raw),
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=30),
        ))
        reset_url = f"{settings.frontend_url}/reset-password?token={raw}"
        if settings.smtp_host:
            await send_email(user.email, "Reset your ACO password", f"Reset your password: {reset_url}")
        elif settings.app_env != "production":
            response["development_token"] = raw
        elif settings.require_email_verification:
            await db.rollback()
            raise HTTPException(503, "Email delivery is not configured")
    await db.commit()
    return response


@router.post("/reset-password")
async def reset_password(payload: dict, db: AsyncSession = Depends(get_db)):
    raw = str(payload.get("token", ""))
    password = str(payload.get("password", ""))
    if len(password) < 12:
        raise HTTPException(422, "Password must contain at least 12 characters")
    token = await db.scalar(select(PasswordResetToken).where(PasswordResetToken.token_hash == token_hash(raw)))
    now = datetime.now(timezone.utc)
    if not token or token.consumed_at or _aware(token.expires_at) <= now:
        raise HTTPException(400, "Reset token is invalid or expired")
    user = await db.get(User, token.user_id)
    if not user:
        raise HTTPException(400, "Account unavailable")
    user.password_hash = hash_password(password)
    token.consumed_at = now
    sessions = (await db.scalars(
        select(AuthSession).where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
    )).all()
    for session in sessions:
        session.revoked_at = now
    await db.commit()
    return {"message": "Password changed. Please sign in again."}
