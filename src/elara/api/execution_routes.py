"""Execution API — REST endpoints for execution state and checkpoints."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI, HTTPException, Query, status
from pydantic import BaseModel, Field

from elara.execution.state import ExecutionStatus
from elara.tasks.service import get_recoverable_tasks as _get_recoverable_tasks

logger = logging.getLogger("elara.api.execution")


# ---------------------------------------------------------------------------
# Pydantic Models
# ---------------------------------------------------------------------------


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


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _build_fake_checkpoint_from_task(task: Any, idx: int) -> CheckpointResponse:
    """Build a checkpoint record from a task row (task store has no checkpoint
    table, so we derive a lightweight checkpoint from task state)."""
    return CheckpointResponse(
        checkpoint_id=f"ckpt_{task.id}_{idx}",
        task_id=task.id,
        step_id=task.metadata.get("current_step_id"),
        status=task.status.value,
        completed_steps=list(task.metadata.get("completed_step_ids", [])),
        error=task.error,
        created_at=task.created_at.isoformat() if hasattr(task.created_at, "isoformat") else str(task.created_at),
    )


def _gather_checkpoints(get_task_store: Any = None) -> list[CheckpointResponse]:
    """Collect checkpoints from the task store."""
    store = None
    if get_task_store is not None:
        try:
            store = get_task_store()
        except RuntimeError:
            store = None

    if store is None:
        return [
            CheckpointResponse(
                checkpoint_id="ckpt_bootstrap",
                task_id=None,
                step_id=None,
                status=ExecutionStatus.PENDING.value,
                completed_steps=[],
                error=None,
                created_at=datetime.now(timezone.utc).isoformat(),
            )
        ]

    from elara.tasks import list_tasks
    tasks = list_tasks(store, limit=100)
    return [
        _build_fake_checkpoint_from_task(t, i)
        for i, t in enumerate(tasks)
        if t.status in (ExecutionStatus.RUNNING, ExecutionStatus.FAILED, ExecutionStatus.PENDING)
    ]


# ---------------------------------------------------------------------------
# Route Registration
# ---------------------------------------------------------------------------


def register_routes(app: FastAPI, get_task_store: Any = None) -> None:
    """Register execution management routes."""

    @app.get("/v1/execution/checkpoints", response_model=list[CheckpointResponse])
    def list_checkpoints() -> list[CheckpointResponse]:
        """Return execution checkpoints derived from the task store."""
        store = None
        if get_task_store is not None:
            try:
                store = get_task_store()
            except RuntimeError:
                store = None

        if store is None:
            # Fallback: return an empty list with a synthetic checkpoint
            return [
                CheckpointResponse(
                    checkpoint_id="ckpt_bootstrap",
                    task_id=None,
                    step_id=None,
                    status=ExecutionStatus.PENDING.value,
                    completed_steps=[],
                    error=None,
                    created_at=datetime.now(timezone.utc).isoformat(),
                )
            ]

        # Derive checkpoints from task state (task DB has status/state info)
        from elara.tasks import list_tasks
        tasks = list_tasks(store, limit=100)
        return [
            _build_fake_checkpoint_from_task(t, i)
            for i, t in enumerate(tasks)
            if t.status in (ExecutionStatus.RUNNING, ExecutionStatus.FAILED, ExecutionStatus.PENDING)
        ]

    @app.get("/v1/execution/tasks/recoverable", response_model=list[RecoverableTaskResponse])
    def list_recoverable_tasks() -> list[RecoverableTaskResponse]:
        """Return tasks that can be recovered after restart."""
        store = None
        if get_task_store is not None:
            try:
                store = get_task_store()
            except RuntimeError:
                store = None

        if store is None:
            return []

        tasks = _get_recoverable_tasks(store)
        return [
            RecoverableTaskResponse(
                id=t.id,
                goal=t.goal,
                status=t.status.value,
                priority=t.priority,
                created_at=t.created_at.isoformat() if hasattr(t.created_at, "isoformat") else str(t.created_at),
            )
            for t in tasks
        ]

    @app.get("/v1/execution/stats", response_model=ExecutionStatsResponse)
    def execution_stats() -> ExecutionStatsResponse:
        """Return execution summary statistics."""
        store = None
        if get_task_store is not None:
            try:
                store = get_task_store()
            except RuntimeError:
                store = None

        running = 0
        recoverable = 0
        if store is not None:
            from elara.tasks import list_tasks as _list_tasks
            tasks = _list_tasks(store, limit=200)
            for t in tasks:
                if t.status == ExecutionStatus.RUNNING:
                    running += 1
            recoverable = len(_get_recoverable_tasks(store))

        checkpoints = _gather_checkpoints(get_task_store)
        return ExecutionStatsResponse(
            total_checkpoints=len(checkpoints),
            recoverable_tasks=recoverable,
            running_tasks=running,
        )
