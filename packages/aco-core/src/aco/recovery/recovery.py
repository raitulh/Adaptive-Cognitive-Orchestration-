from __future__ import annotations

import asyncio
import json
from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from aco.errors import (
    ApprovalRequiredError,
    CancellationError,
    CheckpointError,
    ConfigurationError,
    GraphValidationError,
    PermanentProviderError,
    ToolPermissionError,
    ToolValidationError,
    TransientProviderError,
)
from aco.models import AgentResult, Checkpoint, FailureCategory, TaskNode, Workflow


class CheckpointStore(ABC):
    @abstractmethod
    async def save(self, checkpoint: Checkpoint) -> None:
        raise NotImplementedError

    @abstractmethod
    async def load(self, checkpoint_id: str) -> Checkpoint | None:
        raise NotImplementedError

    @abstractmethod
    async def latest(self, execution_id: str) -> Checkpoint | None:
        raise NotImplementedError

    @abstractmethod
    async def list_for_execution(self, execution_id: str) -> list[Checkpoint]:
        raise NotImplementedError


class InMemoryCheckpointStore(CheckpointStore):
    def __init__(self) -> None:
        self._records: dict[str, list[Checkpoint]] = {}
        self._by_id: dict[str, Checkpoint] = {}

    async def save(self, checkpoint: Checkpoint) -> None:
        self._records.setdefault(checkpoint.execution_id, []).append(checkpoint)
        self._by_id[checkpoint.id] = checkpoint

    async def load(self, checkpoint_id: str) -> Checkpoint | None:
        cp = self._by_id.get(checkpoint_id)
        if cp and cp.expires_at and cp.expires_at <= datetime.now(timezone.utc):
            return None
        return cp

    async def latest(self, execution_id: str) -> Checkpoint | None:
        now = datetime.now(timezone.utc)
        items = [c for c in self._records.get(execution_id, []) if not c.expires_at or c.expires_at > now]
        return items[-1] if items else None

    async def list_for_execution(self, execution_id: str) -> list[Checkpoint]:
        return list(self._records.get(execution_id, []))


class RecoveryEngine:
    """Categorizes failures, manages versioned JSON checkpoints, validates recovery, and replans."""

    CURRENT_CHECKPOINT_SCHEMA = 2

    def __init__(self, checkpoint_store: CheckpointStore | None = None) -> None:
        self.checkpoints = checkpoint_store or InMemoryCheckpointStore()

    @staticmethod
    def serialize_checkpoint(checkpoint: Checkpoint) -> str:
        return checkpoint.model_dump_json()

    @classmethod
    def deserialize_checkpoint(cls, raw_json: str) -> Checkpoint:
        """Safely deserialize JSON checkpoints with explicit schema migration (never pickle)."""
        try:
            payload = json.loads(raw_json)
        except json.JSONDecodeError as exc:
            raise CheckpointError(f"Corrupt checkpoint JSON: {exc}") from exc
        if not isinstance(payload, dict):
            raise CheckpointError("Checkpoint payload must be a JSON object")
        return cls.migrate_checkpoint(payload)

    @classmethod
    def migrate_checkpoint(cls, payload: dict[str, Any]) -> Checkpoint:
        version = int(payload.get("schema_version", 1))
        if version > cls.CURRENT_CHECKPOINT_SCHEMA:
            raise CheckpointError(f"Unsupported checkpoint schema_version {version}")
        if version == 1:
            payload = {
                **payload,
                "schema_version": 2,
                "checkpoint_type": payload.get("checkpoint_type", "workflow"),
                "failed_nodes": payload.get("failed_nodes", []),
            }
        try:
            cp = Checkpoint.model_validate(payload)
        except Exception as exc:
            raise CheckpointError(f"Checkpoint validation failed: {exc}") from exc
        if cp.expires_at and cp.expires_at <= datetime.now(timezone.utc):
            raise CheckpointError(f"Checkpoint '{cp.id}' has expired")
        return cp

    @staticmethod
    def classify_failure(exc: BaseException) -> FailureCategory:
        if isinstance(exc, ApprovalRequiredError):
            return FailureCategory.APPROVAL_REJECTED
        if isinstance(exc, (asyncio.TimeoutError, TimeoutError)):
            return FailureCategory.TIMEOUT
        if isinstance(exc, TransientProviderError):
            msg = str(exc).lower()
            if "429" in msg or "rate" in msg:
                return FailureCategory.RATE_LIMIT
            return FailureCategory.TRANSIENT_NETWORK
        if isinstance(exc, ToolPermissionError):
            return FailureCategory.PERMISSION_DENIED
        if isinstance(exc, (ToolValidationError, GraphValidationError, ConfigurationError, CheckpointError)):
            return FailureCategory.VALIDATION_ERROR
        if isinstance(exc, PermanentProviderError):
            return FailureCategory.PERMANENT_ERROR
        if isinstance(exc, CancellationError):
            return FailureCategory.WORKER_LOST
        return FailureCategory.PERMANENT_ERROR

    @staticmethod
    def should_retry(exc: BaseException, *, attempt: int, max_retries: int) -> bool:
        if attempt >= max_retries:
            return False
        category = RecoveryEngine.classify_failure(exc)
        return category in {
            FailureCategory.TRANSIENT_NETWORK,
            FailureCategory.RATE_LIMIT,
            FailureCategory.TIMEOUT,
            FailureCategory.WORKER_LOST,
        }

    @staticmethod
    def backoff_seconds(attempt: int, *, base_delay: float = 0.25, max_delay: float = 8.0) -> float:
        return min(max_delay, base_delay * (2**attempt))

    async def save_checkpoint(
        self,
        *,
        execution_id: str,
        step_index: int,
        completed_nodes: list[str],
        skipped_nodes: list[str],
        node_outputs: dict[str, AgentResult],
        failed_nodes: list[str] | None = None,
        checkpoint_type: Literal["execution", "workflow", "task", "agent_context", "orchestrator"] = "workflow",
        pending_approval_node: str | None = None,
        ttl_seconds: int | None = None,
        metadata: dict | None = None,
    ) -> Checkpoint:
        expires = datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds) if ttl_seconds else None
        cp = Checkpoint(
            execution_id=execution_id,
            schema_version=self.CURRENT_CHECKPOINT_SCHEMA,
            checkpoint_type=checkpoint_type,
            step_index=step_index,
            completed_nodes=list(completed_nodes),
            skipped_nodes=list(skipped_nodes),
            failed_nodes=list(failed_nodes or []),
            pending_approval_node=pending_approval_node,
            node_outputs=dict(node_outputs),
            state_metadata=dict(metadata or {}),
            expires_at=expires,
        )
        await self.checkpoints.save(cp)
        return cp

    async def load_checkpoint(self, checkpoint_id: str) -> Checkpoint | None:
        return await self.checkpoints.load(checkpoint_id)

    async def restore_latest(self, execution_id: str) -> Checkpoint | None:
        return await self.checkpoints.latest(execution_id)

    @staticmethod
    def build_fallback_node(failed_node: TaskNode, *, fallback_agent_id: str, reason: str) -> TaskNode:
        return TaskNode(
            id=f"{failed_node.id}-recovery",
            name=f"{failed_node.name} (recovery)",
            description=(
                f"Recover failed task '{failed_node.name}'. Error context: {reason}\n"
                f"Original task: {failed_node.description}"
            ),
            agent_id=fallback_agent_id,
            depends_on=list(failed_node.depends_on),
            timeout_seconds=failed_node.timeout_seconds,
            max_retries=0,
            metadata={**failed_node.metadata, "recovered_from": failed_node.id},
        )

    @staticmethod
    def replan_workflow(
        workflow: Workflow,
        *,
        failed_node_id: str,
        fallback_agent_id: str,
        reason: str,
    ) -> Workflow:
        failed = next((n for n in workflow.nodes if n.id == failed_node_id), None)
        if not failed:
            return workflow
        replacement = RecoveryEngine.build_fallback_node(
            failed, fallback_agent_id=fallback_agent_id, reason=reason
        )
        new_nodes: list[TaskNode] = []
        for node in workflow.nodes:
            if node.id == failed_node_id:
                new_nodes.append(replacement)
            else:
                new_deps = [replacement.id if dep == failed_node_id else dep for dep in node.depends_on]
                new_nodes.append(node.model_copy(update={"depends_on": new_deps}))
        return workflow.model_copy(update={"nodes": new_nodes})
