from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import datetime, timedelta, timezone

from aco.observability import configure_otel_exporter
from aco.security.ssrf import build_ssrf_safe_async_client, validate_outbound_url_async
from aco_api.config import get_settings
from aco_api.db import SessionLocal
from aco_api.models import (
    AuthSession,
    Execution,
    MemoryItemRecord,
    TransactionalOutbox,
    WebhookDelivery,
    WebhookRecord,
    WorkerInstance,
)
from aco_api.security import decrypt_secret
from aco_api.services.audit import sign_webhook_payload
from aco_api.services.events_bus import event_hub
from sqlalchemy import delete, or_, select

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("aco.scheduler")
settings = get_settings()
configure_otel_exporter(service_name="aco-scheduler", otlp_endpoint=settings.otel_exporter_otlp_endpoint)


async def run_scheduler_tick() -> dict[str, int]:
    now = datetime.now(timezone.utc)
    relayed = 0
    reclaimed = 0
    purged_memories = 0

    async with SessionLocal() as db:
        # 1. Relay unpublished transactional outbox messages to Redis Streams / subscribers
        outbox_rows = (await db.scalars(
            select(TransactionalOutbox)
            .where(TransactionalOutbox.published_at.is_(None))
            .order_by(TransactionalOutbox.created_at.asc())
            .limit(100)
        )).all()
        for row in outbox_rows:
            await event_hub.publish_local(row.aggregate_id, {
                "id": row.id,
                "execution_id": row.aggregate_id,
                "event_type": row.event_type,
                "message": row.payload.get("message", row.event_type),
                "payload": row.payload,
                "created_at": row.created_at.isoformat(),
            })
            row.published_at = now
            row.attempts += 1
            relayed += 1

        # 2. Requeue expired worker leases proactively
        expired_running = (await db.scalars(
            select(Execution).where(
                Execution.status == "running",
                Execution.lease_expires_at < now,
            )
        )).all()
        for ex in expired_running:
            ex.status = "queued"
            ex.lease_expires_at = None
            reclaimed += 1

        # 3. Mark stale workers offline
        stale_cutoff = now - timedelta(minutes=3)
        stale_workers = (await db.scalars(
            select(WorkerInstance).where(
                WorkerInstance.status == "online",
                WorkerInstance.last_heartbeat_at < stale_cutoff,
            )
        )).all()
        for w in stale_workers:
            w.status = "offline"

        # 4. Purge expired memory records and old revoked sessions
        expired_mems = (await db.scalars(
            select(MemoryItemRecord).where(
                MemoryItemRecord.expires_at.is_not(None),
                MemoryItemRecord.expires_at <= now,
                MemoryItemRecord.deleted_at.is_(None),
            )
        )).all()
        for mem in expired_mems:
            mem.deleted_at = now
            purged_memories += 1

        await db.execute(delete(AuthSession).where(AuthSession.expires_at < now - timedelta(days=30)))

        # 5. Retry transient webhook delivery failures (with exponential backoff cap)
        retried_webhooks = 0
        retry_cutoff = now - timedelta(seconds=30)
        failed_deliveries = (await db.scalars(
            select(WebhookDelivery)
            .where(
                WebhookDelivery.attempts < 3,
                WebhookDelivery.delivered_at <= retry_cutoff,
                or_(WebhookDelivery.status_code.is_(None), WebhookDelivery.status_code >= 500),
            )
            .order_by(WebhookDelivery.delivered_at.asc())
            .limit(20)
        )).all()
        for delivery in failed_deliveries:
            hook = await db.get(WebhookRecord, delivery.webhook_id)
            if not hook or not hook.is_active:
                delivery.attempts = 3
                continue
            delivery.attempts += 1
            delivery.delivered_at = now
            try:
                await validate_outbound_url_async(hook.url)
                raw_secret = decrypt_secret(hook.secret_ciphertext)
                body_bytes = json.dumps({"event": delivery.event_type, "data": delivery.payload}, default=str).encode("utf-8")
                ts = str(int(time.time()))
                sig = sign_webhook_payload(raw_secret, ts, body_bytes)
                async with build_ssrf_safe_async_client(timeout=5.0) as client:
                    resp = await client.post(
                        hook.url,
                        content=body_bytes,
                        headers={
                            "Content-Type": "application/json",
                            "X-ACO-Event": delivery.event_type,
                            "X-ACO-Timestamp": ts,
                            "X-ACO-Signature-256": sig,
                        },
                    )
                    delivery.status_code = resp.status_code
                    delivery.response_body = resp.text[:500]
            except Exception as exc:
                delivery.response_body = f"{type(exc).__name__}: {exc}"[:500]
            retried_webhooks += 1

        await db.commit()

    return {"relayed": relayed, "reclaimed": reclaimed, "purged_memories": purged_memories, "retried_webhooks": retried_webhooks}


async def main() -> None:
    logger.info("ACO scheduler started")
    while True:
        try:
            stats = await run_scheduler_tick()
            if any(stats.values()):
                logger.info("Scheduler tick: %s", stats)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Scheduler tick failed")
        await asyncio.sleep(5)


if __name__ == "__main__":
    asyncio.run(main())
