from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from aco_api.config import get_settings
from aco_api.db import SessionLocal
from aco_api.models import (
    AuthSession,
    Execution,
    MemoryItemRecord,
    TransactionalOutbox,
    WorkerInstance,
)
from aco_api.services.events_bus import event_hub
from sqlalchemy import delete, select

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("aco.scheduler")
settings = get_settings()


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
        await db.commit()

    return {"relayed": relayed, "reclaimed": reclaimed, "purged_memories": purged_memories}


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
