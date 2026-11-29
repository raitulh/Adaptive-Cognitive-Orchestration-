from __future__ import annotations

import hashlib
import hmac
import json
import time
from typing import Any

from aco.security.redaction import redact_secrets
from aco.security.ssrf import build_ssrf_safe_async_client, validate_outbound_url_async
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aco_api.models import AuditLog, Notification, WebhookDelivery, WebhookRecord
from aco_api.security import decrypt_secret


async def record_audit_log(
    db: AsyncSession,
    *,
    organization_id: str,
    actor_user_id: str | None,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    ip_address: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> AuditLog:
    safe_meta = redact_secrets(metadata or {})
    entry = AuditLog(
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        ip_address=ip_address,
        extra_metadata=safe_meta if isinstance(safe_meta, dict) else {},
    )
    db.add(entry)
    await db.flush()
    return entry


async def create_notification(
    db: AsyncSession,
    *,
    organization_id: str,
    title: str,
    body: str,
    user_id: str | None = None,
    severity: str = "info",
) -> Notification:
    note = Notification(
        organization_id=organization_id,
        user_id=user_id,
        title=title[:200],
        body=body[:2000],
        severity=severity,
    )
    db.add(note)
    await db.flush()
    return note


def sign_webhook_payload(secret: str, timestamp: str, body_bytes: bytes) -> str:
    signed_content = f"{timestamp}.".encode("utf-8") + body_bytes
    digest = hmac.new(secret.encode("utf-8"), signed_content, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={digest}"


async def dispatch_webhooks(
    db: AsyncSession,
    *,
    organization_id: str,
    event_type: str,
    payload: dict[str, Any],
) -> None:
    hooks = (await db.scalars(select(WebhookRecord).where(
        WebhookRecord.organization_id == organization_id,
        WebhookRecord.is_active.is_(True),
    ))).all()
    if not hooks:
        return
    body_bytes = json.dumps({"event": event_type, "data": payload}, default=str).encode("utf-8")
    ts = str(int(time.time()))

    for hook in hooks:
        if hook.events and event_type not in hook.events and "*" not in hook.events:
            continue
        status_code: int | None = None
        response_text: str | None = None
        try:
            await validate_outbound_url_async(hook.url)
            raw_secret = decrypt_secret(hook.secret_ciphertext)
            sig = sign_webhook_payload(raw_secret, ts, body_bytes)
            async with build_ssrf_safe_async_client(timeout=5.0) as client:
                resp = await client.post(
                    hook.url,
                    content=body_bytes,
                    headers={
                        "Content-Type": "application/json",
                        "X-ACO-Event": event_type,
                        "X-ACO-Timestamp": ts,
                        "X-ACO-Signature-256": sig,
                    },
                )
                status_code = resp.status_code
                response_text = resp.text[:500]
        except Exception as exc:
            response_text = f"{type(exc).__name__}: {exc}"[:500]
        db.add(WebhookDelivery(
            organization_id=organization_id,
            webhook_id=hook.id,
            event_type=event_type,
            payload=payload,
            status_code=status_code,
            response_body=response_text,
        ))
    await db.flush()
