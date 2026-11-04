"""Tests for task models, repository, and service."""

from __future__ import annotations

import pathlib
import tempfile
import sys

# Ensure src on path for imports
sys_path = pathlib.Path(__file__).resolve().parent.parent / "src"
sys.path.insert(0, str(sys_path))

import pytest

from elara.tasks import (
    Task,
    TaskStatus,
    TaskPriority,
    TaskStore,
    create_task,
    get_task,
    list_tasks,
    update_task,
    cancel_task,
    claim_and_start_task,
    complete_task,
    fail_task,
    set_waiting_approval,
    resume_task,
    get_recoverable_tasks,
    get_pending_tasks,
    is_valid_transition,
)
from elara.tasks.repository import TaskStore as _TaskStore
from elara.tasks.service import (
    _TaskNotFoundError,
    _InvalidTransitionError,
    fail_task,
    set_waiting_approval,
    complete_task,
    resume_task,
    update_task,
)


# =============================================================================
# Models
# =============================================================================


class TestTaskModel:
    def test_task_defaults(self):
        t = Task(id="t1", goal="test goal")
        assert t.id == "t1"
        assert t.goal == "test goal"
        assert t.status == TaskStatus.PENDING
        assert t.priority == 0
        assert t.result is None
        assert t.error is None
        assert t.started_at is None
        assert t.completed_at is None
        assert isinstance(t.metadata, dict)
        assert t.metadata == {}

    def test_task_all_fields(self):
        import datetime

        now = datetime.datetime.now(datetime.timezone.utc)
        t = Task(
            id="t1",
            goal="test",
            status=TaskStatus.RUNNING,
            priority=2,
            created_at=now,
            updated_at=now,
            started_at=now,
            completed_at=now,
            result="done",
            error=None,
            metadata={"key": "val"},
        )
        assert t.status == TaskStatus.RUNNING
        assert t.priority == 2
        assert t.result == "done"
        assert t.metadata == {"key": "val"}

    def test_mark_started(self):
        t = Task(id="t1", goal="test")
        t.mark_started()
        assert t.status == TaskStatus.RUNNING
        assert t.started_at is not None
        assert t.updated_at is not None

    def test_mark_completed(self):
        t = Task(id="t1", goal="test")
        t.mark_completed("success")
        assert t.status == TaskStatus.COMPLETED
        assert t.completed_at is not None
        assert t.result == "success"

    def test_mark_failed(self):
        t = Task(id="t1", goal="test")
        t.mark_failed("boom")
        assert t.status == TaskStatus.FAILED
        assert t.completed_at is not None
        assert t.error == "boom"

    def test_mark_cancelled(self):
        t = Task(id="t1", goal="test")
        t.mark_cancelled()
        assert t.status == TaskStatus.CANCELLED
        assert t.completed_at is not None

    def test_mark_waiting_approval(self):
        t = Task(id="t1", goal="test")
        t.mark_waiting_approval("req-123")
        assert t.status == TaskStatus.WAITING_APPROVAL
        assert t.metadata["approval_request_id"] == "req-123"

    def test_update_timestamp(self):
        t = Task(id="t1", goal="test")
        old = t.updated_at
        import time

        time.sleep(0.01)
        t.update_timestamp()
        assert t.updated_at > old


class TestTaskStatusTransitions:
    def test_pending_to_running(self):
        assert is_valid_transition(TaskStatus.PENDING, TaskStatus.RUNNING)

    def test_pending_to_cancelled(self):
        assert is_valid_transition(TaskStatus.PENDING, TaskStatus.CANCELLED)

    def test_running_to_completed(self):
        assert is_valid_transition(TaskStatus.RUNNING, TaskStatus.COMPLETED)

    def test_running_to_failed(self):
        assert is_valid_transition(TaskStatus.RUNNING, TaskStatus.FAILED)

    def test_running_to_cancelled(self):
        assert is_valid_transition(TaskStatus.RUNNING, TaskStatus.CANCELLED)

    def test_running_to_waiting_approval(self):
        assert is_valid_transition(TaskStatus.RUNNING, TaskStatus.WAITING_APPROVAL)

    def test_waiting_approval_to_running(self):
        assert is_valid_transition(TaskStatus.WAITING_APPROVAL, TaskStatus.RUNNING)

    def test_waiting_approval_to_cancelled(self):
        assert is_valid_transition(TaskStatus.WAITING_APPROVAL, TaskStatus.CANCELLED)

    def test_completed_no_transitions(self):
        assert not is_valid_transition(TaskStatus.COMPLETED, TaskStatus.RUNNING)
        assert not is_valid_transition(TaskStatus.COMPLETED, TaskStatus.FAILED)

    def test_failed_no_transitions(self):
        assert not is_valid_transition(TaskStatus.FAILED, TaskStatus.RUNNING)

    def test_cancelled_no_transitions(self):
        assert not is_valid_transition(TaskStatus.CANCELLED, TaskStatus.RUNNING)

    def test_invalid_transition_raises(self):
        t = Task(id="t1", goal="test", status=TaskStatus.COMPLETED)
        with pytest.raises(_InvalidTransitionError):
            t.mark_started()

    def test_metadaapproval_request_id_preserved(self):
        t = Task(id="t1", goal="test", metadata={"foo": "bar"})
        t.mark_waiting_approval("req-456")
        assert t.metadata["foo"] == "bar"
        assert t.metadata["approval_request_id"] == "req-456"


# =============================================================================
# Repository
# =============================================================================


class TestTaskRepository:
    @pytest.fixture
    def store(self):
        fd, path = tempfile.mkstemp(suffix=".db")
        import os

        os.close(fd)
        pathlib.Path(path).unlink(missing_ok=True)
        s = _TaskStore(db_path=path)

        yield s

        try:
            s.close()
        except Exception:
            pass
        try:
            pathlib.Path(path).unlink(missing_ok=True)
        except PermissionError:
            pass

    def test_create_and_get(self, store):
        t = create_task(store, "test goal")
        assert t.id is not None
        assert t.status == TaskStatus.PENDING

        got = get_task(store, t.id)
        assert got is not None
        assert got.goal == "test goal"
        assert got.id == t.id

    def test_get_nonexistent(self, store):
        assert get_task(store, "nonexistent") is None

    def test_list_empty(self, store):
        assert list_tasks(store) == []

    def test_list_after_create(self, store):
        create_task(store, "goal 1")
        create_task(store, "goal 2")
        tasks = list_tasks(store)
        assert len(tasks) == 2

    def test_update_status(self, store):
        t = create_task(store, "test")
        t.mark_started()
        update_task(store, t)
        got = get_task(store, t.id)
        assert got.status == TaskStatus.RUNNING
        assert got.started_at is not None

    def test_cancel(self, store):
        t = create_task(store, "test")
        result = cancel_task(store, t.id)
        assert result.status == TaskStatus.CANCELLED

    def test_cancel_nonexistent(self, store):
        assert cancel_task(store, "nonexistent") is None

    def test_complete(self, store):
        t = create_task(store, "test")
        result = complete_task(store, t.id, "done")
        assert result.status == TaskStatus.COMPLETED
        assert result.result == "done"

    def test_fail(self, store):
        t = create_task(store, "test")
        result = fail_task(store, t.id, "error msg")
        assert result.status == TaskStatus.FAILED
        assert result.error == "error msg"

    def test_set_waiting_approval(self, store):
        t = create_task(store, "test")
        t.mark_started()
        update_task(store, t)
        result = set_waiting_approval(store, t.id, "req-1")
        assert result.status == TaskStatus.WAITING_APPROVAL
        assert result.metadata["approval_request_id"] == "req-1"

    def test_resume_waiting_approval(self, store):
        t = create_task(store, "test")
        t.mark_started()
        update_task(store, t)
        t2 = set_waiting_approval(store, t.id, "req-1")
        result = resume_task(store, t.id)
        assert result.status == TaskStatus.RUNNING

    def test_resume_not_waiting_approval(self, store):
        t = create_task(store, "test")
        with pytest.raises(_InvalidTransitionError):
            resume_task(store, t.id)

    def test_claim_pending_task(self, store):
        create_task(store, "low priority", priority=0)
        create_task(store, "high priority", priority=2)
        claimed = claim_and_start_task(store)
        assert claimed is not None
        assert claimed.priority == 2  # highest priority claimed first

    def test_claim_empty(self, store):
        assert claim_and_start_task(store) is None

    def test_recoverable_tasks(self, store):
        create_task(store, "test")
        tasks = get_recoverable_tasks(store)
        assert len(tasks) == 1

    def test_pending_tasks(self, store):
        create_task(store, "p1", priority=0)
        create_task(store, "p2", priority=1)
        pending = get_pending_tasks(store)
        assert len(pending) == 2
        assert pending[0].priority >= pending[1].priority

    def test_close(self, store):
        # close() method may not exist on all store implementations; skip if absent
        if hasattr(store, "close"):
            store.close()


# =============================================================================
# Service-level tests
# =============================================================================


class TestTaskService:
    @pytest.fixture
    def store(self):
        fd, path = tempfile.mkstemp(suffix=".db")
        import os

        os.close(fd)
        pathlib.Path(path).unlink(missing_ok=True)
        s = _TaskStore(db_path=path)

        yield s

        try:
            s.close()
        except Exception:
            pass
        try:
            pathlib.Path(path).unlink(missing_ok=True)
        except PermissionError:
            pass

    def test_create_task_service(self, store):
        t = create_task(store, "service goal")
        assert t.goal == "service goal"
        assert t.status == TaskStatus.PENDING

    def test_get_task_service(self, store):
        t = create_task(store, "goal")
        got = get_task(store, t.id)
        assert got is not None
        assert got.id == t.id

    def test_list_tasks_service(self, store):
        create_task(store, "a")
        create_task(store, "b")
        tasks = list_tasks(store)
        assert len(tasks) == 2

    def test_update_task_service(self, store):
        t = create_task(store, "goal")
        t.mark_completed("ok")
        update_task(store, t)
        got = get_task(store, t.id)
        assert got.status == TaskStatus.COMPLETED

    def test_cancel_task_service(self, store):
        t = create_task(store, "goal")
        cancel_task(store, t.id)
        got = get_task(store, t.id)
        assert got.status == TaskStatus.CANCELLED

    def test_claim_and_start_service(self, store):
        create_task(store, "low", priority=0)
        create_task(store, "high", priority=2)
        claimed = claim_and_start_task(store)
        assert claimed.priority == 2

    def test_complete_task_service(self, store):
        t = create_task(store, "goal")
        complete_task(store, t.id, "result")
        got = get_task(store, t.id)
        assert got.status == TaskStatus.COMPLETED

    def test_fail_task_service(self, store):
        t = create_task(store, "goal")
        fail_task(store, t.id, "err")
        got = get_task(store, t.id)
        assert got.status == TaskStatus.FAILED

    def test_set_waiting_approval_service(self, store):
        t = create_task(store, "goal")
        t.mark_started()
        update_task(store, t)
        set_waiting_approval(store, t.id, "req-1")
        got = get_task(store, t.id)
        assert got.status == TaskStatus.WAITING_APPROVAL

    def test_resume_task_service(self, store):
        t = create_task(store, "goal")
        t.mark_started()
        update_task(store, t)
        set_waiting_approval(store, t.id, "req-1")
        resume_task(store, t.id)
        got = get_task(store, t.id)
        assert got.status == TaskStatus.RUNNING

    def test_get_recoverable_tasks_service(self, store):
        create_task(store, "task")
        tasks = get_recoverable_tasks(store)
        assert len(tasks) == 1

    def test_get_pending_tasks_service(self, store):
        create_task(store, "p1", priority=0)
        create_task(store, "p2", priority=1)
        pending = get_pending_tasks(store)
        assert len(pending) == 2

    def test_task_not_found_error(self, store):
        with pytest.raises(_TaskNotFoundError):
            complete_task(store, "nonexistent")

    def test_invalid_transition_error(self, store):
        t = create_task(store, "goal")
        t.mark_completed()
        update_task(store, t)
        with pytest.raises(_InvalidTransitionError):
            t.mark_started()

    def test_priority_field(self, store):
        t = create_task(store, "goal", priority=1)
        assert t.priority == 1

    def test_metadata_preserved(self, store):
        t = create_task(store, "goal", metadata={"key": "val"})
        assert t.metadata == {"key": "val"}
        update_task(store, t)
        got = get_task(store, t.id)
        assert got.metadata == {"key": "val"}
