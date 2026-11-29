from __future__ import annotations

import hashlib
import math
import re
import time
from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from aco.models import MemoryKind


def _default_embed(text: str, dims: int = 64) -> list[float]:
    vec = [0.0] * dims
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    if not tokens:
        return vec
    for token in tokens:
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        bucket = int.from_bytes(digest[:2], "big") % dims
        sign = 1.0 if digest[2] % 2 == 0 else -1.0
        vec[bucket] += sign
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    return sum(x * y for x, y in zip(a, b))


@dataclass
class MemoryRelationship:
    id: str
    source_id: str
    target_id: str
    relation_type: str
    weight: float = 1.0
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class MemoryVersionRecord:
    id: str
    memory_id: str
    version: int
    content: str
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class MemoryAccessLogEntry:
    id: str
    tenant_id: str
    scope: str
    query: str
    returned_ids: list[str]
    latency_ms: float
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class MemoryItem:
    id: str
    scope: str
    kind: str
    content: str
    tenant_id: str = "default"
    agent_id: str | None = None
    importance: float = 0.5
    version: int = 1
    supersedes_id: str | None = None
    archived: bool = False
    embedding: list[float] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    expires_at: datetime | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class MemoryBackend(ABC):
    @abstractmethod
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
        metadata: dict[str, Any] | None = None,
        embedding: list[float] | None = None,
    ) -> MemoryItem:
        raise NotImplementedError

    @abstractmethod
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
        raise NotImplementedError

    @abstractmethod
    async def delete(self, item_id: str, *, tenant_id: str = "default") -> bool:
        raise NotImplementedError


def rrf_fuse_ranks(*rank_lists: list[str], k: int = 60) -> dict[str, float]:
    """Compute Reciprocal Rank Fusion (RRF) scores over multiple ranked ID lists."""
    scores: dict[str, float] = {}
    for ranked_ids in rank_lists:
        for rank_idx, item_id in enumerate(ranked_ids, start=1):
            scores[item_id] = scores.get(item_id, 0.0) + (1.0 / (k + rank_idx))
    return scores


class InMemoryStore(MemoryBackend):
    """Tenant-isolated hybrid RRF memory engine with TTL, versioning, dedup, archiving, and access logs."""

    def __init__(self) -> None:
        self._items: dict[str, MemoryItem] = {}
        self._relationships: list[MemoryRelationship] = []
        self._versions: dict[str, list[MemoryVersionRecord]] = {}
        self._access_logs: list[MemoryAccessLogEntry] = []

    def _is_expired(self, item: MemoryItem, now: datetime) -> bool:
        return item.expires_at is not None and item.expires_at <= now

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
        norm_content = content.strip()
        if deduplicate and not supersedes_id:
            for existing in self._items.values():
                if (
                    existing.tenant_id == tenant_id
                    and existing.scope == scope
                    and existing.kind == kind_val
                    and not existing.archived
                    and not self._is_expired(existing, now)
                    and existing.content.strip() == norm_content
                ):
                    existing.importance = max(existing.importance, max(0.0, min(1.0, float(importance))))
                    existing.metadata.update(metadata or {})
                    return existing

        version = 1
        root_id: str | None = None
        if supersedes_id and supersedes_id in self._items and self._items[supersedes_id].tenant_id == tenant_id:
            parent = self._items[supersedes_id]
            version = parent.version + 1
            root_id = supersedes_id

        expires = now + timedelta(seconds=ttl_seconds) if ttl_seconds is not None else None
        item = MemoryItem(
            id=uuid4().hex,
            scope=scope,
            kind=kind_val,
            content=content,
            tenant_id=tenant_id,
            agent_id=agent_id,
            importance=max(0.0, min(1.0, float(importance))),
            version=version,
            supersedes_id=supersedes_id,
            archived=False,
            embedding=embedding or _default_embed(content),
            metadata=dict(metadata or {}),
            expires_at=expires,
            created_at=now,
        )
        self._items[item.id] = item
        ver_key = root_id or item.id
        self._versions.setdefault(ver_key, []).append(
            MemoryVersionRecord(
                id=uuid4().hex,
                memory_id=item.id,
                version=item.version,
                content=item.content,
                metadata=dict(item.metadata),
                created_at=now,
            )
        )
        return item

    async def link(
        self,
        *,
        source_id: str,
        target_id: str,
        relation_type: str,
        tenant_id: str = "default",
        weight: float = 1.0,
    ) -> MemoryRelationship:
        src = self._items.get(source_id)
        tgt = self._items.get(target_id)
        if not src or not tgt or src.tenant_id != tenant_id or tgt.tenant_id != tenant_id:
            raise KeyError("Cannot link memory items across tenants or missing records")
        rel = MemoryRelationship(
            id=uuid4().hex,
            source_id=source_id,
            target_id=target_id,
            relation_type=relation_type,
            weight=weight,
        )
        self._relationships.append(rel)
        return rel

    async def get(self, item_id: str, *, tenant_id: str = "default") -> MemoryItem | None:
        item = self._items.get(item_id)
        if not item or item.tenant_id != tenant_id or self._is_expired(item, datetime.now(timezone.utc)):
            return None
        return item

    async def archive(self, item_id: str, *, tenant_id: str = "default") -> bool:
        item = self._items.get(item_id)
        if not item or item.tenant_id != tenant_id:
            return False
        item.archived = True
        return True

    async def list_items(
        self,
        *,
        tenant_id: str = "default",
        scope: str | None = None,
        kind: str | MemoryKind | None = None,
        include_archived: bool = False,
        limit: int = 50,
    ) -> list[MemoryItem]:
        now = datetime.now(timezone.utc)
        kind_val = kind.value if isinstance(kind, MemoryKind) else kind
        items = [
            item
            for item in self._items.values()
            if item.tenant_id == tenant_id
            and not self._is_expired(item, now)
            and (include_archived or not item.archived)
            and (scope is None or item.scope == scope)
            and (kind_val is None or item.kind == kind_val)
        ]
        items.sort(key=lambda r: (r.created_at, r.importance), reverse=True)
        return items[:limit]

    async def delete(self, item_id: str, *, tenant_id: str = "default") -> bool:
        item = self._items.get(item_id)
        if not item or item.tenant_id != tenant_id:
            return False
        del self._items[item_id]
        self._relationships = [r for r in self._relationships if r.source_id != item_id and r.target_id != item_id]
        return True

    async def purge_expired(self) -> int:
        now = datetime.now(timezone.utc)
        expired_ids = [k for k, v in self._items.items() if self._is_expired(v, now)]
        for k in expired_ids:
            del self._items[k]
        return len(expired_ids)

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
        include_archived: bool = False,
        limit: int = 10,
    ) -> list[tuple[MemoryItem, float]]:
        t0 = time.perf_counter()
        now = datetime.now(timezone.utc)
        kind_val = kind.value if isinstance(kind, MemoryKind) else kind
        terms = {t for t in re.findall(r"[a-z0-9]+", query.lower()) if t}
        query_vec = _default_embed(query)

        candidates: list[tuple[MemoryItem, float, float, float]] = []
        for item in self._items.values():
            if item.tenant_id != tenant_id or item.scope != scope:
                continue
            if self._is_expired(item, now):
                continue
            if not include_archived and item.archived:
                continue
            if kind_val is not None and item.kind != kind_val:
                continue
            if agent_id is not None and item.agent_id != agent_id:
                continue
            if since is not None and item.created_at < since:
                continue
            if until is not None and item.created_at > until:
                continue
            if metadata_filter and any(item.metadata.get(k) != v for k, v in metadata_filter.items()):
                continue

            hay = (item.content + " " + str(item.metadata)).lower()
            lexical = (sum(1 for t in terms if t in hay) / len(terms)) if terms else 0.0
            vector_sim = max(0.0, _cosine(query_vec, item.embedding))
            if query.strip() and lexical == 0.0 and vector_sim < 0.08:
                continue
            age_hours = max(0.0, (now - item.created_at).total_seconds() / 3600.0)
            recency = 1.0 / (1.0 + (age_hours / 24.0))
            candidates.append((item, lexical, vector_sim, recency))

        if not candidates:
            self._access_logs.append(
                MemoryAccessLogEntry(
                    id=uuid4().hex,
                    tenant_id=tenant_id,
                    scope=scope,
                    query=query,
                    returned_ids=[],
                    latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                )
            )
            return []

        lexical_rank = [c[0].id for c in sorted(candidates, key=lambda r: (r[1], r[0].importance), reverse=True)]
        vector_rank = [c[0].id for c in sorted(candidates, key=lambda r: (r[2], r[0].importance), reverse=True)]
        importance_rank = [c[0].id for c in sorted(candidates, key=lambda r: r[0].importance, reverse=True)]
        recency_rank = [c[0].id for c in sorted(candidates, key=lambda r: r[3], reverse=True)]

        rrf_scores = rrf_fuse_ranks(lexical_rank, vector_rank, importance_rank, recency_rank, k=60)
        by_id = {c[0].id: (c[0], c[1], c[2], c[3]) for c in candidates}

        ranked: list[tuple[MemoryItem, float]] = []
        for item_id, rrf_score in sorted(
            rrf_scores.items(),
            key=lambda kv: (kv[1], by_id[kv[0]][1], by_id[kv[0]][2]),
            reverse=True,
        ):
            item, lexical, vec_sim, _ = by_id[item_id]
            blended = round((0.60 * rrf_score * 15.0) + (0.25 * lexical) + (0.15 * vec_sim), 6)
            ranked.append((item, blended))

        sliced = ranked[:limit]
        self._access_logs.append(
            MemoryAccessLogEntry(
                id=uuid4().hex,
                tenant_id=tenant_id,
                scope=scope,
                query=query,
                returned_ids=[item.id for item, _ in sliced],
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
            )
        )
        return sliced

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

    def relationships_for(self, item_id: str, *, tenant_id: str = "default") -> list[MemoryRelationship]:
        item = self._items.get(item_id)
        if not item or item.tenant_id != tenant_id:
            return []
        return [r for r in self._relationships if r.source_id == item_id or r.target_id == item_id]

    def versions_for(self, item_id: str) -> list[MemoryVersionRecord]:
        if item_id in self._versions:
            return list(self._versions[item_id])
        item = self._items.get(item_id)
        if item and item.supersedes_id:
            return list(self._versions.get(item.supersedes_id, []))
        return []

    def access_logs(self, *, tenant_id: str = "default", limit: int = 50) -> list[MemoryAccessLogEntry]:
        rows = [row for row in self._access_logs if row.tenant_id == tenant_id]
        return list(reversed(rows[-limit:]))


class MemoryEvaluator:
    """Computes Recall@K, Precision@K, MRR, nDCG, and retrieval latency for any MemoryBackend."""

    @staticmethod
    async def evaluate(
        store: MemoryBackend,
        *,
        queries: Sequence[dict[str, Any]],
        scope: str,
        tenant_id: str = "default",
        k: int = 5,
    ) -> dict[str, float]:
        if not queries:
            return {
                "queries": 0.0,
                "recall_at_k": 0.0,
                "precision_at_k": 0.0,
                "mrr": 0.0,
                "ndcg": 0.0,
                "mean_latency_ms": 0.0,
            }

        recalls: list[float] = []
        precisions: list[float] = []
        mrrs: list[float] = []
        ndcgs: list[float] = []
        latencies: list[float] = []

        for row in queries:
            q_text = str(row["query"])
            expected_ids: set[str] = set(row["relevant_ids"])
            t0 = time.perf_counter()
            hits = await store.search(scope=scope, query=q_text, tenant_id=tenant_id, limit=k)
            latencies.append((time.perf_counter() - t0) * 1000.0)
            hit_ids = [h.id for h in hits[:k]]
            matched = [1.0 if hid in expected_ids else 0.0 for hid in hit_ids]

            recalls.append(sum(matched) / max(1, len(expected_ids)))
            precisions.append(sum(matched) / max(1, min(k, len(hit_ids) or k)))

            rr = 0.0
            for idx, rel in enumerate(matched, start=1):
                if rel > 0:
                    rr = 1.0 / idx
                    break
            mrrs.append(rr)

            dcg = sum(rel / math.log2(idx + 1) for idx, rel in enumerate(matched, start=1))
            ideal_len = min(k, len(expected_ids))
            idcg = sum(1.0 / math.log2(idx + 1) for idx in range(1, ideal_len + 1)) or 1.0
            ndcgs.append(dcg / idcg)

        n = float(len(queries))
        return {
            "queries": n,
            "recall_at_k": round(sum(recalls) / n, 4),
            "precision_at_k": round(sum(precisions) / n, 4),
            "mrr": round(sum(mrrs) / n, 4),
            "ndcg": round(sum(ndcgs) / n, 4),
            "mean_latency_ms": round(sum(latencies) / n, 3),
        }
