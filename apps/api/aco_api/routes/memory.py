from __future__ import annotations

import re
import time
from datetime import datetime, timedelta, timezone

from aco.memory.store import _cosine, _default_embed, rrf_fuse_ranks
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aco_api.db import get_db
from aco_api.dependencies import get_project_in_org, require_org_context
from aco_api.models import (
    MemoryAccessLog,
    MemoryEmbedding,
    MemoryItemRecord,
    MemoryRelationshipRecord,
    MemoryVersion,
    Organization,
    OrganizationMember,
    User,
)
from aco_api.schemas import MemoryCreate, MemorySearchIn
from aco_api.security import _aware

router = APIRouter(prefix="/api/v1/memory", tags=["memory"])


def _mem_dict(row: MemoryItemRecord) -> dict:
    return {
        "id": row.id,
        "organization_id": row.organization_id,
        "project_id": row.project_id,
        "agent_id": row.agent_id,
        "execution_id": row.execution_id,
        "scope": row.scope,
        "memory_type": row.memory_type,
        "content": row.content,
        "importance": row.importance,
        "version": row.version,
        "supersedes_id": row.supersedes_id,
        "archived": row.archived,
        "metadata": row.extra_metadata,
        "expires_at": row.expires_at,
        "created_at": row.created_at,
    }


@router.get("")
async def list_memories(
    project_id: str | None = None,
    memory_type: str | None = None,
    scope: str | None = None,
    limit: int = 50,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    now = datetime.now(timezone.utc)
    stmt = select(MemoryItemRecord).where(
        MemoryItemRecord.organization_id == org.id,
        MemoryItemRecord.deleted_at.is_(None),
        MemoryItemRecord.archived.is_(False),
    )
    if project_id:
        await get_project_in_org(db, org, project_id)
        stmt = stmt.where(MemoryItemRecord.project_id == project_id)
    if memory_type:
        stmt = stmt.where(MemoryItemRecord.memory_type == memory_type)
    if scope:
        stmt = stmt.where(MemoryItemRecord.scope == scope)
    rows = (await db.scalars(stmt.order_by(MemoryItemRecord.created_at.desc()).limit(max(1, min(limit, 100))))).all()
    active = [r for r in rows if not r.expires_at or _aware(r.expires_at) > now]
    return [_mem_dict(r) for r in active]


@router.get("/access-logs")
async def list_memory_access_logs(
    project_id: str | None = None,
    limit: int = 50,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    stmt = select(MemoryAccessLog).where(MemoryAccessLog.organization_id == org.id)
    if project_id:
        await get_project_in_org(db, org, project_id)
        stmt = stmt.where(MemoryAccessLog.project_id == project_id)
    rows = (await db.scalars(stmt.order_by(MemoryAccessLog.created_at.desc()).limit(max(1, min(limit, 100))))).all()
    return [
        {
            "id": r.id,
            "project_id": r.project_id,
            "scope": r.scope,
            "query": r.query,
            "returned_ids": r.returned_ids,
            "latency_ms": r.latency_ms,
            "created_at": r.created_at,
        }
        for r in rows
    ]


@router.post("", status_code=201)
async def create_memory(
    payload: MemoryCreate,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("developer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    if payload.project_id:
        await get_project_in_org(db, org, payload.project_id)
    version = 1
    if payload.supersedes_id:
        prev = await db.get(MemoryItemRecord, payload.supersedes_id)
        if prev and prev.organization_id == org.id:
            version = prev.version + 1
    expires = datetime.now(timezone.utc) + timedelta(seconds=payload.ttl_seconds) if payload.ttl_seconds else None
    item = MemoryItemRecord(
        organization_id=org.id,
        project_id=payload.project_id,
        agent_id=payload.agent_id,
        scope=payload.scope,
        memory_type=payload.memory_type,
        content=payload.content,
        importance=payload.importance,
        version=version,
        supersedes_id=payload.supersedes_id,
        archived=False,
        extra_metadata=payload.metadata,
        expires_at=expires,
    )
    db.add(item)
    await db.flush()
    vec = _default_embed(payload.content)
    db.add(MemoryEmbedding(
        organization_id=org.id,
        memory_item_id=item.id,
        model="aco-hash-64",
        dimensions=len(vec),
        vector_json=vec,
    ))
    db.add(MemoryVersion(
        organization_id=org.id,
        memory_item_id=item.id,
        version=version,
        content=payload.content,
        extra_metadata=payload.metadata,
    ))
    await db.commit()
    await db.refresh(item)
    return _mem_dict(item)


@router.get("/{memory_id}")
async def get_memory(
    memory_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    row = await db.get(MemoryItemRecord, memory_id)
    if not row or row.organization_id != org.id or row.deleted_at is not None:
        raise HTTPException(404, "Memory item not found")
    rels = (await db.scalars(select(MemoryRelationshipRecord).where(
        MemoryRelationshipRecord.organization_id == org.id,
        (MemoryRelationshipRecord.source_memory_id == memory_id) | (MemoryRelationshipRecord.target_memory_id == memory_id),
    ))).all()
    versions = (await db.scalars(
        select(MemoryVersion)
        .where(MemoryVersion.organization_id == org.id, MemoryVersion.memory_item_id == memory_id)
        .order_by(MemoryVersion.version.desc())
    )).all()
    data = _mem_dict(row)
    data["relationships"] = [
        {"id": r.id, "source_id": r.source_memory_id, "target_id": r.target_memory_id, "relation_type": r.relation_type, "weight": r.weight}
        for r in rels
    ]
    data["versions"] = [
        {"id": v.id, "version": v.version, "content": v.content, "metadata": v.extra_metadata, "created_at": v.created_at}
        for v in versions
    ]
    return data


@router.get("/{memory_id}/versions")
async def get_memory_versions(
    memory_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    row = await db.get(MemoryItemRecord, memory_id)
    if not row or row.organization_id != org.id:
        raise HTTPException(404, "Memory item not found")
    versions = (await db.scalars(
        select(MemoryVersion)
        .where(MemoryVersion.organization_id == org.id, MemoryVersion.memory_item_id == memory_id)
        .order_by(MemoryVersion.version.desc())
    )).all()
    return [
        {"id": v.id, "version": v.version, "content": v.content, "metadata": v.extra_metadata, "created_at": v.created_at}
        for v in versions
    ]


@router.delete("/{memory_id}", status_code=204)
async def delete_memory(
    memory_id: str,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("developer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    row = await db.get(MemoryItemRecord, memory_id)
    if not row or row.organization_id != org.id or row.deleted_at is not None:
        raise HTTPException(404, "Memory item not found")
    row.deleted_at = datetime.now(timezone.utc)
    await db.commit()
    return Response(status_code=204)


@router.post("/search")
async def search_memories(
    payload: MemorySearchIn,
    ctx: tuple[User, Organization, OrganizationMember] = Depends(require_org_context("viewer")),
    db: AsyncSession = Depends(get_db),
):
    _, org, _ = ctx
    t0 = time.perf_counter()
    now = datetime.now(timezone.utc)
    stmt = select(MemoryItemRecord).where(
        MemoryItemRecord.organization_id == org.id,
        MemoryItemRecord.deleted_at.is_(None),
        MemoryItemRecord.archived.is_(False),
    )
    if payload.project_id:
        await get_project_in_org(db, org, payload.project_id)
        stmt = stmt.where(MemoryItemRecord.project_id == payload.project_id)
    if payload.scope:
        stmt = stmt.where(MemoryItemRecord.scope == payload.scope)
    if payload.memory_type:
        stmt = stmt.where(MemoryItemRecord.memory_type == payload.memory_type)
    if payload.agent_id:
        stmt = stmt.where(MemoryItemRecord.agent_id == payload.agent_id)

    candidates = (await db.scalars(stmt.limit(500))).all()
    cand_ids = [c.id for c in candidates]
    emb_rows = (await db.scalars(
        select(MemoryEmbedding).where(MemoryEmbedding.memory_item_id.in_(cand_ids))
    )).all() if cand_ids else []
    emb_map = {e.memory_item_id: e.vector_json for e in emb_rows}

    terms = {t for t in re.findall(r"[a-z0-9]+", payload.query.lower()) if t}
    q_vec = _default_embed(payload.query)
    valid: list[tuple[MemoryItemRecord, float, float, float]] = []
    for item in candidates:
        if item.expires_at and _aware(item.expires_at) <= now:
            continue
        hay = (item.content + " " + str(item.extra_metadata)).lower()
        lexical = (sum(1 for t in terms if t in hay) / len(terms)) if terms else 0.0
        vec = emb_map.get(item.id) or _default_embed(item.content)
        sim = max(0.0, _cosine(q_vec, vec))
        if payload.query.strip() and lexical == 0.0 and sim < 0.08:
            continue
        age_hours = max(0.0, (now - _aware(item.created_at)).total_seconds() / 3600.0)
        recency = 1.0 / (1.0 + (age_hours / 24.0))
        valid.append((item, lexical, sim, recency))

    results: list[dict] = []
    if valid:
        lex_rank = [c[0].id for c in sorted(valid, key=lambda r: (r[1], r[0].importance), reverse=True)]
        vec_rank = [c[0].id for c in sorted(valid, key=lambda r: (r[2], r[0].importance), reverse=True)]
        imp_rank = [c[0].id for c in sorted(valid, key=lambda r: r[0].importance, reverse=True)]
        rec_rank = [c[0].id for c in sorted(valid, key=lambda r: r[3], reverse=True)]
        rrf_scores = rrf_fuse_ranks(lex_rank, vec_rank, imp_rank, rec_rank, k=60)
        by_id = {c[0].id: c for c in valid}
        ranked: list[tuple[float, dict]] = []
        for item_id, rrf_val in rrf_scores.items():
            item, lexical, sim, _ = by_id[item_id]
            score = round((0.60 * rrf_val * 15.0) + (0.25 * lexical) + (0.15 * sim), 4)
            out = _mem_dict(item)
            out["score"] = score
            out["rrf_score"] = round(rrf_val, 6)
            ranked.append((score, out))
        ranked.sort(key=lambda r: r[0], reverse=True)
        results = [item for _, item in ranked[:payload.limit]]

    db.add(MemoryAccessLog(
        organization_id=org.id,
        project_id=payload.project_id,
        scope=payload.scope or "all",
        query=payload.query[:500],
        returned_ids=[r["id"] for r in results],
        latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
    ))
    await db.commit()
    return results
