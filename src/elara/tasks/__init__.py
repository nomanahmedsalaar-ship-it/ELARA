"""Task Engine — background task execution system for ELARA."""

from elara.tasks.models import Task, TaskStatus, TaskPriority, is_valid_transition
from elara.tasks.repository import TaskStore
from elara.tasks.service import (
    cancel_task,
    claim_and_start_task,
    complete_task,
    create_task,
    fail_task,
    get_task,
    get_pending_tasks,
    get_recoverable_tasks,
    list_tasks,
    resume_task,
    set_waiting_approval,
    update_task,
)
from elara.tasks.triggers import TriggerRegistry, TriggerEngine
from elara.tasks.scheduler import TaskScheduler

__all__ = [
    "Task",
    "TaskStatus",
    "TaskPriority",
    "is_valid_transition",
    "TaskStore",
    "create_task",
    "get_task",
    "list_tasks",
    "update_task",
    "cancel_task",
    "claim_and_start_task",
    "complete_task",
    "fail_task",
    "get_pending_tasks",
    "get_recoverable_tasks",
    "resume_task",
    "set_waiting_approval",
    "TriggerRegistry",
    "TriggerEngine",
    "TaskScheduler",
]
