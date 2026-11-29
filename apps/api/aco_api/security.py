from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import struct
import time
from datetime import datetime, timedelta, timezone

from aco.security.envelope import EnvelopeCipher
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aco_api.config import get_settings
from aco_api.models import AuthSession, RefreshToken, User

_password_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)

ROLE_RANK: dict[str, int] = {
    "viewer": 1,
    "developer": 2,
    "admin": 3,
    "owner": 4,
}


def hash_password(password: str) -> str:
    return _password_hasher.hash(password)


def verify_password(password: str, encoded: str) -> bool:
    try:
        return _password_hasher.verify(encoded, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def token_hash(token: str) -> str:
    pepper = get_settings().secret_key.encode("utf-8")
    return hmac.new(pepper, token.encode("utf-8"), hashlib.sha256).hexdigest()


def get_cipher() -> EnvelopeCipher:
    settings = get_settings()
    return EnvelopeCipher(settings.effective_encryption_key)


def encrypt_secret(plaintext: str) -> str:
    return get_cipher().encrypt(plaintext)


def decrypt_secret(envelope_ciphertext: str) -> str:
    return get_cipher().decrypt(envelope_ciphertext)


def generate_totp_secret() -> str:
    return base64.b32encode(os.urandom(20)).decode("ascii").rstrip("=")


def verify_totp_code(secret_b32: str, code: str, *, window: int = 1) -> bool:
    cleaned = code.strip().replace(" ", "")
    if not cleaned.isdigit() or len(cleaned) != 6:
        return False
    padded = secret_b32 + ("=" * ((8 - len(secret_b32) % 8) % 8))
    try:
        key = base64.b32decode(padded.upper(), casefold=True)
    except Exception:
        return False
    counter = int(time.time()) // 30
    for offset in range(-window, window + 1):
        msg = struct.pack(">Q", counter + offset)
        digest = hmac.new(key, msg, hashlib.sha1).digest()
        pos = digest[-1] & 0x0F
        truncated = struct.unpack(">I", digest[pos : pos + 4])[0] & 0x7FFFFFFF
        expected = f"{truncated % 1_000_000:06d}"
        if secrets.compare_digest(expected, cleaned):
            return True
    return False


def totp_provisioning_uri(secret_b32: str, email: str, issuer: str = "ACO") -> str:
    return f"otpauth://totp/{issuer}:{email}?secret={secret_b32}&issuer={issuer}&digits=6&period=30"


def _aware(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def create_cookie_session(
    response: Response,
    raw_token: str,
    raw_refresh: str,
    csrf_token: str,
    expires_at: datetime,
    refresh_expires_at: datetime,
) -> None:
    settings = get_settings()
    secure = settings.is_production
    response.set_cookie(
        settings.session_cookie_name,
        raw_token,
        httponly=True,
        secure=secure,
        samesite="lax",
        path="/",
        expires=expires_at,
    )
    response.set_cookie(
        settings.refresh_cookie_name,
        raw_refresh,
        httponly=True,
        secure=secure,
        samesite="lax",
        path="/api/v1/auth",
        expires=refresh_expires_at,
    )
    response.set_cookie(
        settings.csrf_cookie_name,
        csrf_token,
        httponly=False,
        secure=secure,
        samesite="lax",
        path="/",
        expires=expires_at,
    )


def clear_auth_cookies(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(settings.session_cookie_name, path="/")
    response.delete_cookie(settings.refresh_cookie_name, path="/api/v1/auth")
    response.delete_cookie(settings.csrf_cookie_name, path="/")


async def create_session(
    db: AsyncSession,
    user: User,
    response: Response,
    *,
    organization_id: str | None = None,
    remember_me: bool = False,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> AuthSession:
    settings = get_settings()
    raw = secrets.token_urlsafe(48)
    raw_refresh = secrets.token_urlsafe(48)
    csrf = secrets.token_urlsafe(24)
    ttl_hours = settings.remember_session_ttl_hours if remember_me else settings.session_ttl_hours
    expires = datetime.now(timezone.utc) + timedelta(hours=ttl_hours)
    refresh_expires = datetime.now(timezone.utc) + timedelta(days=settings.refresh_ttl_days)

    session = AuthSession(
        user_id=user.id,
        active_organization_id=organization_id,
        token_hash=token_hash(raw),
        ip_address=ip_address,
        user_agent=user_agent[:250] if user_agent else None,
        expires_at=expires,
    )
    db.add(session)
    await db.flush()
    db.add(RefreshToken(
        session_id=session.id,
        user_id=user.id,
        family_id=secrets.token_hex(16),
        token_hash=token_hash(raw_refresh),
        expires_at=refresh_expires,
    ))
    await db.flush()
    create_cookie_session(response, raw, raw_refresh, csrf, expires, refresh_expires)
    return session


async def current_session_and_user(request: Request, db: AsyncSession) -> tuple[AuthSession, User]:
    settings = get_settings()
    raw = request.cookies.get(settings.session_cookie_name)
    if not raw:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    session = await db.scalar(select(AuthSession).where(AuthSession.token_hash == token_hash(raw)))
    now = datetime.now(timezone.utc)
    if not session or session.revoked_at is not None or _aware(session.expires_at) <= now:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired")
    user = await db.get(User, session.user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account unavailable")
    return session, user


async def current_user(request: Request, db: AsyncSession) -> User:
    _, user = await current_session_and_user(request, db)
    return user


def enforce_csrf(request: Request) -> None:
    settings = get_settings()
    if request.method.upper() in {"GET", "HEAD", "OPTIONS"}:
        return
    # API-key authenticated SDK endpoints do not rely on browser cookie sessions.
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer aco_live_") or request.url.path.startswith("/api/v1/sdk/"):
        return
    if settings.session_cookie_name not in request.cookies:
        return
    cookie = request.cookies.get(settings.csrf_cookie_name)
    header = request.headers.get("x-csrf-token")
    if not cookie or not header or not secrets.compare_digest(cookie, header):
        raise HTTPException(status_code=403, detail="CSRF validation failed")
