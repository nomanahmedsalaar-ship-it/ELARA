"""Execution API — account-scoped execution state and checkpoints."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI, Request
from pydantic import BaseModel

from elara.api.auth_routes import get_current_user
from elara.execution.state import ExecutionStatus
from elara.tasks.models import TaskStatus

logger = logging.getLogger("elara.api.execution")


class CheckpointResponse(BaseModel):
    checkpoint_id: str
    task_id: str | None = None
    step_id: str | None = None
    status: str
    completed_steps: list[str]
    error: str | None = None
    created_at: str


class RecoverableTaskResponse(BaseModel):
    id: str
    goal: str
    status: str
    priority: int
    created_at: str


class ExecutionStatsResponse(BaseModel):
    total_checkpoints: int
    recoverable_tasks: int
    running_tasks: int


def _build_fake_checkpoint_from_task(task: Any, idx: int) -> CheckpointResponse:
    return CheckpointResponse(
        checkpoint_id=f"ckpt_{task.id}_{idx}",
        task_id=task.id,
        step_id=task.metadata.get("current_step_id"),
        status=task.status.value,
        completed_steps=list(task.metadata.get("completed_step_ids", [])),
        error=task.error,
        created_at=task.created_at.isoformat() if hasattr(task.created_at, "isoformat") else str(task.created_at),
    )


def _owned_tasks(request: Request, get_task_store: Any) -> list[Any]:
    owner_id = str(get_current_user(request)["sub"])
    store = get_task_store()
    # Ownership is applied in SQL before results are returned. Legacy/system
    # tasks with NULL owner_id are intentionally excluded from member APIs.
    return store.list_for_owner(owner_id, limit=200)


def register_routes(app: FastAPI, get_task_store: Any = None) -> None:
    """Register execution endpoints scoped to the authenticated account."""

    @app.get("/v1/execution/checkpoints", response_model=list[CheckpointResponse])
    def list_checkpoints(request: Request) -> list[CheckpointResponse]:
        if get_task_store is None:
            return []
        tasks = _owned_tasks(request, get_task_store)
        return [
            _build_fake_checkpoint_from_task(task, i)
            for i, task in enumerate(tasks)
            if task.status in (ExecutionStatus.RUNNING, ExecutionStatus.FAILED, ExecutionStatus.PENDING)
        ]

    @app.get("/v1/execution/tasks/recoverable", response_model=list[RecoverableTaskResponse])
    def list_recoverable_tasks(request: Request) -> list[RecoverableTaskResponse]:
        if get_task_store is None:
            return []
        tasks = _owned_tasks(request, get_task_store)
        recoverable = (TaskStatus.PENDING, TaskStatus.RUNNING, TaskStatus.WAITING_APPROVAL)
        return [
            RecoverableTaskResponse(
                id=task.id,
                goal=task.goal,
                status=task.status.value,
                priority=task.priority,
                created_at=task.created_at.isoformat() if hasattr(task.created_at, "isoformat") else str(task.created_at),
            )
            for task in tasks if task.status in recoverable
        ]

    @app.get("/v1/execution/stats", response_model=ExecutionStatsResponse)
    def execution_stats(request: Request) -> ExecutionStatsResponse:
        if get_task_store is None:
            return ExecutionStatsResponse(total_checkpoints=0, recoverable_tasks=0, running_tasks=0)
        tasks = _owned_tasks(request, get_task_store)
        active = (TaskStatus.RUNNING, TaskStatus.FAILED, TaskStatus.PENDING)
        recoverable = (TaskStatus.PENDING, TaskStatus.RUNNING, TaskStatus.WAITING_APPROVAL)
        checkpoints = [task for task in tasks if task.status in active]
        return ExecutionStatsResponse(
            total_checkpoints=len(checkpoints),
            recoverable_tasks=sum(task.status in recoverable for task in tasks),
            running_tasks=sum(task.status is TaskStatus.RUNNING for task in tasks),
        )
