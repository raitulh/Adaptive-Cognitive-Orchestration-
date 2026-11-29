from __future__ import annotations

from aco.errors import InvalidStateTransitionError
from aco.models import ExecutionStatus, TaskStatus

EXECUTION_TERMINAL_STATES = frozenset({
    ExecutionStatus.COMPLETED,
    ExecutionStatus.FAILED,
    ExecutionStatus.CANCELLED,
    ExecutionStatus.TIMED_OUT,
})

TASK_TERMINAL_STATES = frozenset({
    TaskStatus.COMPLETED,
    TaskStatus.FAILED,
    TaskStatus.CANCELLED,
    TaskStatus.SKIPPED,
})

EXECUTION_TRANSITIONS: dict[ExecutionStatus, frozenset[ExecutionStatus]] = {
    ExecutionStatus.CREATED: frozenset({
        ExecutionStatus.PENDING,
        ExecutionStatus.PLANNING,
        ExecutionStatus.QUEUED,
        ExecutionStatus.CANCELLED,
    }),
    ExecutionStatus.PENDING: frozenset({
        ExecutionStatus.PLANNING,
        ExecutionStatus.QUEUED,
        ExecutionStatus.RUNNING,
        ExecutionStatus.CANCELLED,
    }),
    ExecutionStatus.PLANNING: frozenset({
        ExecutionStatus.VALIDATED,
        ExecutionStatus.QUEUED,
        ExecutionStatus.RUNNING,
        ExecutionStatus.FAILED,
        ExecutionStatus.CANCELLED,
    }),
    ExecutionStatus.VALIDATED: frozenset({
        ExecutionStatus.QUEUED,
        ExecutionStatus.RUNNING,
        ExecutionStatus.CANCELLED,
        ExecutionStatus.FAILED,
    }),
    ExecutionStatus.QUEUED: frozenset({
        ExecutionStatus.RUNNING,
        ExecutionStatus.PLANNING,
        ExecutionStatus.CANCELLED,
        ExecutionStatus.FAILED,
    }),
    ExecutionStatus.RUNNING: frozenset({
        ExecutionStatus.WAITING_APPROVAL,
        ExecutionStatus.RETRYING,
        ExecutionStatus.RECOVERING,
        ExecutionStatus.COMPLETED,
        ExecutionStatus.FAILED,
        ExecutionStatus.CANCELLED,
        ExecutionStatus.TIMED_OUT,
    }),
    ExecutionStatus.WAITING_APPROVAL: frozenset({
        ExecutionStatus.QUEUED,
        ExecutionStatus.RUNNING,
        ExecutionStatus.CANCELLED,
        ExecutionStatus.TIMED_OUT,
        ExecutionStatus.FAILED,
    }),
    ExecutionStatus.RETRYING: frozenset({
        ExecutionStatus.QUEUED,
        ExecutionStatus.RUNNING,
        ExecutionStatus.RECOVERING,
        ExecutionStatus.FAILED,
        ExecutionStatus.CANCELLED,
    }),
    ExecutionStatus.RECOVERING: frozenset({
        ExecutionStatus.QUEUED,
        ExecutionStatus.RUNNING,
        ExecutionStatus.COMPLETED,
        ExecutionStatus.FAILED,
        ExecutionStatus.CANCELLED,
    }),
    ExecutionStatus.COMPLETED: frozenset(),
    ExecutionStatus.FAILED: frozenset({ExecutionStatus.QUEUED, ExecutionStatus.RECOVERING}),
    ExecutionStatus.CANCELLED: frozenset({ExecutionStatus.QUEUED}),
    ExecutionStatus.TIMED_OUT: frozenset({ExecutionStatus.QUEUED}),
}

TASK_TRANSITIONS: dict[TaskStatus, frozenset[TaskStatus]] = {
    TaskStatus.PENDING: frozenset({
        TaskStatus.READY,
        TaskStatus.CLAIMED,
        TaskStatus.RUNNING,
        TaskStatus.WAITING_APPROVAL,
        TaskStatus.SKIPPED,
        TaskStatus.CANCELLED,
    }),
    TaskStatus.READY: frozenset({
        TaskStatus.CLAIMED,
        TaskStatus.RUNNING,
        TaskStatus.WAITING,
        TaskStatus.WAITING_APPROVAL,
        TaskStatus.SKIPPED,
        TaskStatus.CANCELLED,
    }),
    TaskStatus.CLAIMED: frozenset({
        TaskStatus.RUNNING,
        TaskStatus.RETRYING,
        TaskStatus.FAILED,
        TaskStatus.CANCELLED,
    }),
    TaskStatus.RUNNING: frozenset({
        TaskStatus.WAITING,
        TaskStatus.WAITING_APPROVAL,
        TaskStatus.RETRYING,
        TaskStatus.COMPLETED,
        TaskStatus.FAILED,
        TaskStatus.CANCELLED,
    }),
    TaskStatus.WAITING: frozenset({
        TaskStatus.READY,
        TaskStatus.RUNNING,
        TaskStatus.CANCELLED,
        TaskStatus.FAILED,
    }),
    TaskStatus.WAITING_APPROVAL: frozenset({
        TaskStatus.READY,
        TaskStatus.RUNNING,
        TaskStatus.COMPLETED,
        TaskStatus.CANCELLED,
        TaskStatus.FAILED,
    }),
    TaskStatus.RETRYING: frozenset({
        TaskStatus.READY,
        TaskStatus.CLAIMED,
        TaskStatus.RUNNING,
        TaskStatus.FAILED,
        TaskStatus.CANCELLED,
    }),
    TaskStatus.COMPLETED: frozenset(),
    TaskStatus.FAILED: frozenset({TaskStatus.RETRYING, TaskStatus.READY}),
    TaskStatus.CANCELLED: frozenset(),
    TaskStatus.SKIPPED: frozenset(),
}


def validate_execution_transition(current: str | ExecutionStatus, target: str | ExecutionStatus) -> ExecutionStatus:
    cur = ExecutionStatus(current)
    nxt = ExecutionStatus(target)
    if cur == nxt:
        return nxt
    allowed = EXECUTION_TRANSITIONS.get(cur, frozenset())
    if nxt not in allowed:
        raise InvalidStateTransitionError(
            f"Invalid execution transition: '{cur.value}' -> '{nxt.value}'"
        )
    return nxt


def validate_task_transition(current: str | TaskStatus, target: str | TaskStatus) -> TaskStatus:
    cur = TaskStatus(current)
    nxt = TaskStatus(target)
    if cur == nxt:
        return nxt
    allowed = TASK_TRANSITIONS.get(cur, frozenset())
    if nxt not in allowed:
        raise InvalidStateTransitionError(
            f"Invalid task transition: '{cur.value}' -> '{nxt.value}'"
        )
    return nxt
