from __future__ import annotations

import asyncio
import json
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from aco_api.config import get_settings
from aco_api.models import ExecutionEventRecord, TransactionalOutbox


class ExecutionEventStreamHub:
    """In-process + Redis Streams event bridge with transactional outbox persistence."""

    def __init__(self) -> None:
        self._subscribers: dict[str, set[asyncio.Queue[dict[str, Any]]]] = defaultdict(set)
        self._redis = None
        settings = get_settings()
        if settings.redis_url:
            try:
                import redis.asyncio as aioredis
                self._redis = aioredis.from_url(settings.redis_url, decode_responses=True)
            except Exception:
                self._redis = None

    def subscribe(self, execution_id: str) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=256)
        self._subscribers[execution_id].add(q)
        return q

    def unsubscribe(self, execution_id: str, q: asyncio.Queue[dict[str, Any]]) -> None:
        if execution_id in self._subscribers:
            self._subscribers[execution_id].discard(q)
            if not self._subscribers[execution_id]:
                del self._subscribers[execution_id]

    async def publish_local(self, execution_id: str, event_dict: dict[str, Any]) -> None:
        for q in tuple(self._subscribers.get(execution_id, set())):
            try:
                q.put_nowait(event_dict)
            except asyncio.QueueFull:
                pass
        if self._redis is not None:
            try:
                await self._redis.xadd(
                    f"aco:events:{execution_id}",
                    {"data": json.dumps(event_dict, default=str)},
                    maxlen=1000,
                )
            except Exception:
                pass

    async def publish_stream_job(self, execution_id: str, organization_id: str, payload: dict[str, Any]) -> bool:
        if self._redis is None:
            return False
        try:
            await self._redis.xadd(
                "aco:executions",
                {
                    "execution_id": execution_id,
                    "organization_id": organization_id,
                    "payload": json.dumps(payload, default=str),
                },
                maxlen=10000,
            )
            return True
        except Exception:
            return False


event_hub = ExecutionEventStreamHub()


async def record_execution_event_with_outbox(
    db: AsyncSession,
    *,
    organization_id: str,
    execution_id: str,
    event_type: str,
    message: str,
    payload: dict[str, Any] | None = None,
    trace_id: str | None = None,
) -> ExecutionEventRecord:
    ev = ExecutionEventRecord(
        organization_id=organization_id,
        execution_id=execution_id,
        event_type=event_type,
        message=message[:500],
        trace_id=trace_id or execution_id,
        payload=payload or {},
    )
    db.add(ev)
    db.add(TransactionalOutbox(
        organization_id=organization_id,
        aggregate_type="execution",
        aggregate_id=execution_id,
        event_type=event_type,
        payload={"execution_id": execution_id, "message": message[:500], **(payload or {})},
    ))
    await db.flush()
    await event_hub.publish_local(
        execution_id,
        {
            "id": ev.id,
            "execution_id": execution_id,
            "event_type": event_type,
            "message": ev.message,
            "payload": ev.payload,
            "created_at": (ev.created_at or datetime.now(timezone.utc)).isoformat(),
        },
    )
    return ev
