from __future__ import annotations

import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from aco.memory.store import (
    MemoryBackend,
    MemoryItem,
    _cosine,
    _default_embed,
    rrf_fuse_ranks,
)
from aco.models import MemoryKind
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aco_api.models import (
    MemoryAccessLog,
    MemoryEmbedding,
    MemoryItemRecord,
    MemoryRelationshipRecord,
    MemoryVersion,
)


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


class PgMemoryStore(MemoryBackend):
    """Durable SQL-backed MemoryBackend (PostgreSQL + pgvector/GIN or async SQLite) with RRF hybrid ranking."""

    def __init__(self, db: AsyncSession, *, project_id: str | None = None, execution_id: str | None = None) -> None:
        self.db = db
        self.project_id = project_id
        self.execution_id = execution_id

    async def add(
        self,
        *,
        scope: str,
        kind: str | MemoryKind,
        content: str,
        tenant_id: str = "default",
        agent_id: str | None = None,
        importance: float = 0.5,
        ttl_seconds: int | None = None,
        supersedes_id: str | None = None,
        deduplicate: bool = False,
        metadata: dict[str, Any] | None = None,
        embedding: list[float] | None = None,
    ) -> MemoryItem:
        now = datetime.now(timezone.utc)
        kind_val = kind.value if isinstance(kind, MemoryKind) else str(kind)
        if deduplicate and not supersedes_id:
            existing_rows = (
                await self.db.execute(
                    select(MemoryItemRecord).where(
                        MemoryItemRecord.organization_id == tenant_id,
                        MemoryItemRecord.scope == scope,
                        MemoryItemRecord.memory_type == kind_val,
                        MemoryItemRecord.archived.is_(False),
                        MemoryItemRecord.deleted_at.is_(None),
                    )
                )
            ).scalars().all()
            norm_in = content.strip()
            for existing in existing_rows:
                if existing.content.strip() == norm_in and (
                    existing.expires_at is None or _as_utc(existing.expires_at) > now
                ):
                    existing.importance = max(existing.importance, max(0.0, min(1.0, float(importance))))
                    existing.extra_metadata = {**existing.extra_metadata, **(metadata or {})}
                    await self.db.flush()
                    emb_row = (
                        await self.db.execute(
                            select(MemoryEmbedding).where(MemoryEmbedding.memory_item_id == existing.id)
                        )
                    ).scalar_one_or_none()
                    return self._to_item(existing, emb_row.vector_json if emb_row else [])

        version = 1
        if supersedes_id:
            parent = (
                await self.db.execute(
                    select(MemoryItemRecord).where(
                        MemoryItemRecord.id == supersedes_id,
                        MemoryItemRecord.organization_id == tenant_id,
                    )
                )
            ).scalar_one_or_none()
            if parent:
                version = parent.version + 1

        expires = now + timedelta(seconds=ttl_seconds) if ttl_seconds is not None else None
        vec = embedding or _default_embed(content)
        row = MemoryItemRecord(
            organization_id=tenant_id,
            project_id=self.project_id,
            agent_id=agent_id,
            execution_id=self.execution_id,
            scope=scope,
            memory_type=kind_val,
            content=content,
            importance=max(0.0, min(1.0, float(importance))),
            version=version,
            supersedes_id=supersedes_id,
            archived=False,
            extra_metadata=dict(metadata or {}),
            expires_at=expires,
            created_at=now,
        )
        self.db.add(row)
        await self.db.flush()

        emb = MemoryEmbedding(
            organization_id=tenant_id,
            memory_item_id=row.id,
            model="aco-hash-64",
            dimensions=len(vec),
            vector_json=vec,
        )
        self.db.add(emb)
        self.db.add(
            MemoryVersion(
                organization_id=tenant_id,
                memory_item_id=row.id,
                version=version,
                content=content,
                extra_metadata=dict(metadata or {}),
                created_at=now,
            )
        )
        await self.db.flush()
        return self._to_item(row, vec)

    async def link(
        self,
        *,
        source_id: str,
        target_id: str,
        relation_type: str,
        tenant_id: str = "default",
        weight: float = 1.0,
    ) -> MemoryRelationshipRecord:
        rel = MemoryRelationshipRecord(
            organization_id=tenant_id,
            source_memory_id=source_id,
            target_memory_id=target_id,
            relation_type=relation_type,
            weight=weight,
        )
        self.db.add(rel)
        await self.db.flush()
        return rel

    async def delete(self, item_id: str, *, tenant_id: str = "default") -> bool:
        row = (
            await self.db.execute(
                select(MemoryItemRecord).where(
                    MemoryItemRecord.id == item_id,
                    MemoryItemRecord.organization_id == tenant_id,
                )
            )
        ).scalar_one_or_none()
        if not row:
            return False
        row.deleted_at = datetime.now(timezone.utc)
        await self.db.flush()
        return True

    async def search_with_scores(
        self,
        *,
        scope: str,
        query: str,
        tenant_id: str = "default",
        kind: str | MemoryKind | None = None,
        agent_id: str | None = None,
        metadata_filter: dict[str, Any] | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: int = 10,
    ) -> list[tuple[MemoryItem, float]]:
        t0 = time.perf_counter()
        now = datetime.now(timezone.utc)
        kind_val = kind.value if isinstance(kind, MemoryKind) else kind
        stmt = select(MemoryItemRecord).where(
            MemoryItemRecord.organization_id == tenant_id,
            MemoryItemRecord.scope == scope,
            MemoryItemRecord.deleted_at.is_(None),
            MemoryItemRecord.archived.is_(False),
        )
        if kind_val:
            stmt = stmt.where(MemoryItemRecord.memory_type == kind_val)
        if agent_id:
            stmt = stmt.where(MemoryItemRecord.agent_id == agent_id)
        if self.project_id:
            stmt = stmt.where(MemoryItemRecord.project_id == self.project_id)

        rows = (await self.db.execute(stmt)).scalars().all()
        ids = [r.id for r in rows]
        emb_map: dict[str, list[float]] = {}
        if ids:
            embs = (
                await self.db.execute(
                    select(MemoryEmbedding).where(MemoryEmbedding.memory_item_id.in_(ids))
                )
            ).scalars().all()
            emb_map = {e.memory_item_id: list(e.vector_json or []) for e in embs}

        terms = {t for t in re.findall(r"[a-z0-9]+", query.lower()) if t}
        query_vec = _default_embed(query)
        candidates: list[tuple[MemoryItemRecord, float, float, float, list[float]]] = []

        for r in rows:
            if r.expires_at and _as_utc(r.expires_at) <= now:
                continue
            created = _as_utc(r.created_at)
            if since and created < _as_utc(since):
                continue
            if until and created > _as_utc(until):
                continue
            if metadata_filter and any(r.extra_metadata.get(k) != v for k, v in metadata_filter.items()):
                continue
            vec = emb_map.get(r.id) or _default_embed(r.content)
            hay = (r.content + " " + str(r.extra_metadata)).lower()
            lexical = (sum(1 for t in terms if t in hay) / len(terms)) if terms else 0.0
            vec_sim = max(0.0, _cosine(query_vec, vec))
            if query.strip() and lexical == 0.0 and vec_sim < 0.08:
                continue
            age_hours = max(0.0, (now - created).total_seconds() / 3600.0)
            recency = 1.0 / (1.0 + (age_hours / 24.0))
            candidates.append((r, lexical, vec_sim, recency, vec))

        if not candidates:
            self.db.add(
                MemoryAccessLog(
                    organization_id=tenant_id,
                    project_id=self.project_id,
                    scope=scope,
                    query=query[:500],
                    returned_ids=[],
                    latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                )
            )
            await self.db.flush()
            return []

        lex_rank = [c[0].id for c in sorted(candidates, key=lambda x: (x[1], x[0].importance), reverse=True)]
        vec_rank = [c[0].id for c in sorted(candidates, key=lambda x: (x[2], x[0].importance), reverse=True)]
        imp_rank = [c[0].id for c in sorted(candidates, key=lambda x: x[0].importance, reverse=True)]
        rec_rank = [c[0].id for c in sorted(candidates, key=lambda x: x[3], reverse=True)]
        rrf_scores = rrf_fuse_ranks(lex_rank, vec_rank, imp_rank, rec_rank, k=60)
        by_id = {c[0].id: c for c in candidates}

        out: list[tuple[MemoryItem, float]] = []
        for item_id, rrf_val in sorted(
            rrf_scores.items(),
            key=lambda kv: (kv[1], by_id[kv[0]][1], by_id[kv[0]][2]),
            reverse=True,
        )[:limit]:
            rec_row, lex, vs, _, vec = by_id[item_id]
            score = round((0.60 * rrf_val * 15.0) + (0.25 * lex) + (0.15 * vs), 6)
            out.append((self._to_item(rec_row, vec), score))

        self.db.add(
            MemoryAccessLog(
                organization_id=tenant_id,
                project_id=self.project_id,
                scope=scope,
                query=query[:500],
                returned_ids=[item.id for item, _ in out],
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
            )
        )
        await self.db.flush()
        return out

    async def search(
        self,
        *,
        scope: str,
        query: str,
        tenant_id: str = "default",
        kind: str | MemoryKind | None = None,
        agent_id: str | None = None,
        metadata_filter: dict[str, Any] | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: int = 10,
    ) -> list[MemoryItem]:
        rows = await self.search_with_scores(
            scope=scope,
            query=query,
            tenant_id=tenant_id,
            kind=kind,
            agent_id=agent_id,
            metadata_filter=metadata_filter,
            since=since,
            until=until,
            limit=limit,
        )
        return [item for item, _ in rows]

    @staticmethod
    def _to_item(row: MemoryItemRecord, vec: list[float]) -> MemoryItem:
        return MemoryItem(
            id=row.id,
            scope=row.scope,
            kind=row.memory_type,
            content=row.content,
            tenant_id=row.organization_id,
            agent_id=row.agent_id,
            importance=row.importance,
            version=row.version,
            supersedes_id=row.supersedes_id,
            archived=row.archived,
            embedding=vec,
            metadata=dict(row.extra_metadata or {}),
            expires_at=_as_utc(row.expires_at) if row.expires_at else None,
            created_at=_as_utc(row.created_at),
        )
