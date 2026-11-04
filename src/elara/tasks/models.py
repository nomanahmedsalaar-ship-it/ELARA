"""Task models — domain objects for the Task Engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any


class TaskPriority(StrEnum):
    """Task execution priority levels."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class TaskStatus(StrEnum):
    """Task lifecycle statuses."""

    PENDING = "pending"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class _InvalidTransitionError(Exception):
    """Raised when an invalid task status transition is attempted."""

    def __init__(self, current: TaskStatus, target: TaskStatus):
        super().__init__(
            f"Invalid status transition: {current.value} → {target.value}"
        )


_VALID_TRANSITIONS: dict[TaskStatus, set[TaskStatus]] = {
    TaskStatus.PENDING: {
        TaskStatus.RUNNING,
        TaskStatus.CANCELLED,
        TaskStatus.WAITING_APPROVAL,
    },
    TaskStatus.RUNNING: {
        TaskStatus.WAITING_APPROVAL,
        TaskStatus.COMPLETED,
        TaskStatus.FAILED,
        TaskStatus.CANCELLED,
    },
    TaskStatus.WAITING_APPROVAL: {TaskStatus.RUNNING, TaskStatus.CANCELLED},
    TaskStatus.COMPLETED: set(),
    TaskStatus.FAILED: set(),
    TaskStatus.CANCELLED: set(),
}

# Allow terminal-state transitions to other terminal states (e.g. FAILED→CANCELLED
# is not allowed, but PENDING→FAILED is allowed directly)
_ALLOWED_TERMINAL_FROM: dict[TaskStatus, set[TaskStatus]] = {
    TaskStatus.PENDING: {TaskStatus.COMPLETED, TaskStatus.FAILED},
}


def is_valid_transition(current: TaskStatus, target: TaskStatus) -> bool:
    """Check if a status transition is valid."""
    if target == current:
        # Same-status no-op is valid only for non-terminal states.
        # Terminal states (COMPLETED, FAILED, CANCELLED) reject re-entry.
        return not _is_terminal(current)
    allowed = _VALID_TRANSITIONS.get(current, set())
    if target in allowed:
        return True
    # Allow PENDING → terminal states directly
    return target in _ALLOWED_TERMINAL_FROM.get(current, set())


def _is_terminal(status: TaskStatus) -> bool:
    return status in (TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED)


@dataclass
class Task:
    """A background task managed by the Task Engine."""

    id: str
    goal: str
    status: TaskStatus = TaskStatus.PENDING
    priority: int = 0
    created_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    updated_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    started_at: datetime | None = None
    completed_at: datetime | None = None
    result: str | None = None
    error: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def update_timestamp(self) -> None:
        self.updated_at = datetime.now(timezone.utc)

    def mark_started(self) -> None:
        if not is_valid_transition(self.status, TaskStatus.RUNNING):
            raise _InvalidTransitionError(self.status, TaskStatus.RUNNING)
        self.status = TaskStatus.RUNNING
        self.started_at = datetime.now(timezone.utc)
        self.update_timestamp()

    def mark_completed(self, result: str | None = None) -> None:
        if not is_valid_transition(self.status, TaskStatus.COMPLETED):
            raise _InvalidTransitionError(self.status, TaskStatus.COMPLETED)
        self.status = TaskStatus.COMPLETED
        self.completed_at = datetime.now(timezone.utc)
        self.result = result
        self.update_timestamp()

    def mark_failed(self, error: str) -> None:
        if not is_valid_transition(self.status, TaskStatus.FAILED):
            raise _InvalidTransitionError(self.status, TaskStatus.FAILED)
        self.status = TaskStatus.FAILED
        self.completed_at = datetime.now(timezone.utc)
        self.error = error
        self.update_timestamp()

    def mark_cancelled(self) -> None:
        if not is_valid_transition(self.status, TaskStatus.CANCELLED):
            raise _InvalidTransitionError(self.status, TaskStatus.CANCELLED)
        self.status = TaskStatus.CANCELLED
        self.completed_at = datetime.now(timezone.utc)
        self.update_timestamp()

    def mark_waiting_approval(self, approval_request_id: str) -> None:
        if not is_valid_transition(
            self.status, TaskStatus.WAITING_APPROVAL
        ):
            raise _InvalidTransitionError(
                self.status, TaskStatus.WAITING_APPROVAL
            )
        self.status = TaskStatus.WAITING_APPROVAL
        self.metadata["approval_request_id"] = approval_request_id
        self.metadata["approval_request_created_at"] = datetime.now(timezone.utc).isoformat()
        self.update_timestamp()
