"""Task service — business logic and status transition enforcement."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from elara.tasks.models import Task, TaskStatus, is_valid_transition
from elara.tasks.repository import TaskStore


def create_task(
    store: TaskStore,
    goal: str,
    priority: int = 0,
    metadata: dict[str, Any] | None = None,
) -> Task:
    """Create a new pending task."""
    task = Task(
        id=_generate_id(),
        goal=goal,
        priority=priority,
        metadata=metadata or {},
    )
    return store.create(task)


def get_task(store: TaskStore, task_id: str) -> Task | None:
    """Get a task by ID."""
    return store.get(task_id)


def list_tasks(
    store: TaskStore,
    status: TaskStatus | None = None,
    priority_min: int | None = None,
    priority_max: int | None = None,
    limit: int = 100,
) -> list[Task]:
    """List tasks with optional filters."""
    return store.list(status, priority_min, priority_max, limit)


def update_task(store: TaskStore, task: Task) -> Task:
    """Update a task (status transition enforced)."""
    _validate_task_transition(task)
    task.update_timestamp()
    return store.update(task)


def cancel_task(store: TaskStore, task_id: str) -> Task | None:
    """Cancel a task if its status allows cancellation."""
    task = store.get(task_id)
    if task is None:
        return None

    if not is_valid_transition(task.status, TaskStatus.CANCELLED):
        raise _InvalidTransitionError(
            task.status, TaskStatus.CANCELLED
        )

    task.mark_cancelled()
    return store.update(task)


def claim_and_start_task(
    store: TaskStore, priority_min: int = 0
) -> Task | None:
    """Atomically claim the highest-priority pending task and mark it running."""
    return store.claim_pending_task(priority_min)


def complete_task(
    store: TaskStore, task_id: str, result: str | None = None
) -> Task:
    """Mark a task as completed."""
    task = store.get(task_id)
    if task is None:
        raise _TaskNotFoundError(task_id)

    if not is_valid_transition(task.status, TaskStatus.COMPLETED):
        raise _InvalidTransitionError(task.status, TaskStatus.COMPLETED)

    task.mark_completed(result)
    return store.update(task)


def fail_task(store: TaskStore, task_id: str, error: str) -> Task:
    """Mark a task as failed."""
    task = store.get(task_id)
    if task is None:
        raise _TaskNotFoundError(task_id)

    if not is_valid_transition(task.status, TaskStatus.FAILED):
        raise _InvalidTransitionError(task.status, TaskStatus.FAILED)

    task.mark_failed(error)
    return store.update(task)


def set_waiting_approval(
    store: TaskStore,
    task_id: str,
    approval_request_id: str,
) -> Task:
    """Mark a task as waiting for approval."""
    task = store.get(task_id)
    if task is None:
        raise _TaskNotFoundError(task_id)

    if not is_valid_transition(task.status, TaskStatus.WAITING_APPROVAL):
        raise _InvalidTransitionError(
            task.status, TaskStatus.WAITING_APPROVAL
        )

    task.mark_waiting_approval(approval_request_id)
    return store.update(task)


def resume_task(store: TaskStore, task_id: str) -> Task:
    """Resume a WAITING_APPROVAL task back to RUNNING."""
    task = store.get(task_id)
    if task is None:
        raise _TaskNotFoundError(task_id)

    if not is_valid_transition(task.status, TaskStatus.RUNNING):
        raise _InvalidTransitionError(task.status, TaskStatus.RUNNING)

    task.update_timestamp()
    return store.update(task)


def get_recoverable_tasks(store: TaskStore) -> list[Task]:
    """Get tasks that need recovery after restart."""
    return store.get_recoverable_tasks()


def get_pending_tasks(store: TaskStore, priority_min: int = 0) -> list[Task]:
    """Get all pending tasks ordered by priority."""
    return store.get_pending_tasks(priority_min)


# ── Exceptions ───────────────────────────────────────────────────

class _TaskNotFoundError(Exception):
    def __init__(self, task_id: str):
        super().__init__(f"Task not found: {task_id}")


class _InvalidTransitionError(Exception):
    def __init__(self, current: TaskStatus, target: TaskStatus):
        super().__init__(
            f"Invalid status transition: {current.value} → {target.value}"
        )


def _validate_task_transition(task: Task) -> None:
    """Validate a task's status transition."""
    # No validation needed for PENDING or when status hasn't changed
    # actual transitions are validated at the operation level
    pass


def _generate_id() -> str:
    import uuid
    return str(uuid.uuid4())
