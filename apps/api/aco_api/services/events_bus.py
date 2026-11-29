from __future__ import annotations

import asyncio
import json
import time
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
        self._redis_backoff_until: float = 0.0
        settings = get_settings()
        if settings.redis_url:
            try:
                import redis.asyncio as aioredis
                self._redis = aioredis.from_url(
                    settings.redis_url,
                    decode_responses=True,
                    socket_connect_timeout=1.5,
                    socket_timeout=3.0,
                )
            except Exception:
                self._redis = None

    @property
    def redis_available(self) -> bool:
        return self._redis is not None and time.monotonic() >= self._redis_backoff_until

    def _trip_redis_backoff(self, seconds: float = 15.0) -> None:
        self._redis_backoff_until = time.monotonic() + seconds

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
        if self.redis_available:
            assert self._redis is not None
            try:
                await self._redis.xadd(
                    f"aco:events:{execution_id}",
                    {"data": json.dumps(event_dict, default=str)},
                    maxlen=1000,
                )
            except Exception:
                self._trip_redis_backoff()

    async def publish_stream_job(self, execution_id: str, organization_id: str, payload: dict[str, Any]) -> bool:
        if not self.redis_available:
            return False
        assert self._redis is not None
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
            self._trip_redis_backoff()
            return False

    async def wait_for_stream_job(self, *, last_id: str = "$", block_ms: int = 1000) -> tuple[str | None, str]:
        """Wait briefly on Redis Stream aco:executions so workers wake immediately without hot polling."""
        if not self.redis_available:
            return None, last_id
        assert self._redis is not None
        try:
            resp = await self._redis.xread({"aco:executions": last_id}, count=1, block=block_ms)
            if resp:
                _, entries = resp[0]
                if entries:
                    msg_id, fields = entries[-1]
                    return fields.get("execution_id"), str(msg_id)
        except Exception:
            self._trip_redis_backoff()
        return None, last_id

    async def pump_redis_events(
        self,
        execution_id: str,
        queue: asyncio.Queue[dict[str, Any]],
        stop_event: asyncio.Event,
    ) -> None:
        """Bridge cross-process Redis Streams execution events into local SSE queues."""
        if self._redis is None:
            return
        last_id = "0-0"
        stream_key = f"aco:events:{execution_id}"
        while not stop_event.is_set():
            if not self.redis_available:
                await asyncio.sleep(1.0)
                continue
            assert self._redis is not None
            try:
                resp = await self._redis.xread({stream_key: last_id}, count=50, block=1000)
                if not resp:
                    continue
                for _, entries in resp:
                    for msg_id, fields in entries:
                        last_id = str(msg_id)
                        raw_data = fields.get("data")
                        if not raw_data:
                            continue
                        try:
                            event_obj = json.loads(raw_data)
                            queue.put_nowait(event_obj)
                        except asyncio.QueueFull:
                            pass
                        except Exception:
                            pass
            except asyncio.CancelledError:
                raise
            except Exception:
                self._trip_redis_backoff()
                await asyncio.sleep(1.0)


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
    outbox_row = TransactionalOutbox(
        organization_id=organization_id,
        aggregate_type="execution",
        aggregate_id=execution_id,
        event_type=event_type,
        payload={"execution_id": execution_id, "message": message[:500], **(payload or {})},
    )
    db.add(outbox_row)
    await db.flush()
    was_redis_ok = event_hub.redis_available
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
    if was_redis_ok and event_hub.redis_available:
        outbox_row.published_at = datetime.now(timezone.utc)
    return ev
