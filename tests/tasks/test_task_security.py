"""Tests for the Task API endpoints — lightweight version."""

from __future__ import annotations

import pathlib
import sys
import tempfile
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "src"))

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
    get_pending_tasks,
    get_recoverable_tasks,
    is_valid_transition,
)
from elara.tasks.repository import TaskStore as _TaskStore
from elara.tasks.models import _InvalidTransitionError
from elara.tasks.service import _TaskNotFoundError, _InvalidTransitionError  # noqa: F401, _InvalidTransitionError


class _StoreFixture:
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


class TestTaskAndScheduleOwnership(_StoreFixture):
    def test_task_queries_are_scoped_to_owner(self, store):
        from elara.tasks import create_task

        task_a = create_task(store, "private A", owner_id="user-a")
        task_b = create_task(store, "private B", owner_id="user-b")
        legacy = create_task(store, "legacy system task")

        assert store.get_for_owner(task_a.id, "user-a").id == task_a.id
        assert store.get_for_owner(task_a.id, "user-b") is None
        assert store.get_for_owner(legacy.id, "user-a") is None
        assert [t.id for t in store.list_for_owner("user-a")] == [task_a.id]
        assert store.count_for_owner("user-a") == 1
        assert store.count_for_owner("user-b") == 1
        assert task_b.owner_id == "user-b"

    def test_task_owner_is_immutable_during_updates(self, store):
        from elara.tasks import create_task

        task = create_task(store, "owned", owner_id="user-a")
        task.owner_id = "user-b"
        store.update(task)

        assert store.get_for_owner(task.id, "user-a") is not None
        assert store.get_for_owner(task.id, "user-b") is None

    def test_schedules_are_scoped_to_owner(self, store):
        store.create_schedule(
            "schedule-a", "goal-a", "* * * * *", owner_id="user-a"
        )
        store.create_schedule(
            "schedule-b", "goal-b", "* * * * *", owner_id="user-b"
        )
        store.create_schedule(
            "schedule-legacy", "legacy", "* * * * *"
        )

        assert store.get_schedule_for_owner("schedule-a", "user-a") is not None
        assert store.get_schedule_for_owner("schedule-a", "user-b") is None
        assert store.get_schedule_for_owner("schedule-legacy", "user-a") is None
        assert [s["id"] for s in store.list_schedules_for_owner("user-a")] == [
            "schedule-a"
        ]
        assert not store.delete_schedule_for_owner("schedule-a", "user-b")
        assert store.delete_schedule_for_owner("schedule-a", "user-a")

    def test_legacy_database_migration_keeps_owner_null(self, tmp_path):
        import sqlite3
        from elara.tasks.repository import TaskStore

        db_path = tmp_path / "legacy.db"
        conn = sqlite3.connect(db_path)
        conn.execute("""
            CREATE TABLE tasks (
                id TEXT PRIMARY KEY, goal TEXT NOT NULL, status TEXT NOT NULL,
                priority INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL, started_at TEXT, completed_at TEXT,
                result TEXT, error TEXT, metadata TEXT NOT NULL DEFAULT '{}'
            )
        """)
        conn.execute("""
            CREATE TABLE schedules (
                id TEXT PRIMARY KEY, name TEXT, task_template TEXT NOT NULL,
                cron_expression TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1,
                proactive INTEGER NOT NULL DEFAULT 0, chat_id TEXT,
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                last_run_at TEXT, next_run_at TEXT
            )
        """)
        conn.commit()
        conn.close()

        store = TaskStore(db_path=db_path)
        with store._connect() as migrated:
            task_columns = {
                row["name"] for row in migrated.execute("PRAGMA table_info(tasks)")
            }
            schedule_columns = {
                row["name"] for row in migrated.execute("PRAGMA table_info(schedules)")
            }
        assert "owner_id" in task_columns
        assert "owner_id" in schedule_columns


# =============================================================================
# Phase 6 — SECURITY + HARDENING
# =============================================================================


class TestTaskInputValidation(_StoreFixture):
    def test_create_task_empty_goal_rejected(self, store):
        with pytest.raises(ValueError, match="non-empty"):
            create_task(store, "")

    def test_create_task_whitespace_goal_rejected(self, store):
        with pytest.raises(ValueError, match="non-empty"):
            create_task(store, "   ")

    def test_create_task_invalid_priority_low(self, store):
        with pytest.raises(ValueError, match="priority"):
            create_task(store, "goal", priority=-1)

    def test_create_task_invalid_priority_high(self, store):
        with pytest.raises(ValueError, match="priority"):
            create_task(store, "goal", priority=3)

    def test_get_task_empty_id_returns_none(self, store):
        assert get_task(store, "") is None

    def test_cancel_task_empty_id_returns_none(self, store):
        assert cancel_task(store, "") is None

    def test_resume_task_not_found_raises(self, store):
        with pytest.raises(_TaskNotFoundError):
            resume_task(store, "nonexistent")

    def test_complete_task_not_found_raises(self, store):
        with pytest.raises(_TaskNotFoundError):
            complete_task(store, "nonexistent")

    def test_fail_task_not_found_raises(self, store):
        with pytest.raises(_TaskNotFoundError):
            fail_task(store, "nonexistent", "some error")

    def test_set_waiting_approval_empty_request_id(self, store):
        t = create_task(store, "goal")
        t.mark_started()
        store.update(t)
        with pytest.raises(ValueError, match="non-empty"):
            set_waiting_approval(store, t.id, "")

    def test_set_waiting_approval_none_request_id(self, store):
        t = create_task(store, "goal")
        t.mark_started()
        store.update(t)
        with pytest.raises(ValueError, match="non-empty"):
            set_waiting_approval(store, t.id, None)  # type: ignore[arg-type]

    def test_set_waiting_approval_not_found_raises(self, store):
        with pytest.raises(_TaskNotFoundError):
            set_waiting_approval(store, "nonexistent", "req-1")

    def test_claim_with_invalid_priority_min_clamped(self, store):
        claim_and_start_task(store, priority_min=5)
        claim_and_start_task(store, priority_min=-5)

    def test_create_task_with_metadata(self, store):
        t = create_task(store, "goal", metadata={"key": "val"})
        assert t.metadata == {"key": "val"}

    def test_create_task_metadata_default_empty(self, store):
        t = create_task(store, "goal")
        assert t.metadata == {}


class TestTaskStatusIntegrity(_StoreFixture):
    def test_terminal_state_no_further_transitions(self, store):
        t = create_task(store, "goal")
        complete_task(store, t.id, "done")
        # Re-fetch from store to get persisted terminal state
        completed = get_task(store, t.id)
        assert completed.status == TaskStatus.COMPLETED
        with pytest.raises(_InvalidTransitionError):
            complete_task(store, completed.id, "late")
        with pytest.raises(_InvalidTransitionError):
            fail_task(store, completed.id, "late")
        with pytest.raises(_InvalidTransitionError):
            cancel_task(store, completed.id)

    def test_completed_task_not_modifiable_via_api(self, store):
        t = create_task(store, "goal")
        complete_task(store, t.id, "result")
        # Use service-layer cancel which goes through store
        with pytest.raises(_InvalidTransitionError):
            cancel_task(store, t.id)

    def test_failed_task_not_modifiable(self, store):
        t = create_task(store, "goal")
        fail_task(store, t.id, "error")
        with pytest.raises(_InvalidTransitionError):
            cancel_task(store, t.id)
        with pytest.raises(_InvalidTransitionError):
            resume_task(store, t.id)

    def test_cancelled_task_not_resumable(self, store):
        t = create_task(store, "goal")
        cancel_task(store, t.id)
        with pytest.raises(_InvalidTransitionError):
            resume_task(store, t.id)

    def test_cancelled_task_not_completable(self, store):
        t = create_task(store, "goal")
        cancel_task(store, t.id)
        with pytest.raises(_InvalidTransitionError):
            complete_task(store, t.id, "result")

    def test_timestamps_set_on_creation(self, store):
        t = create_task(store, "goal")
        assert t.created_at is not None
        assert t.updated_at is not None
        # Both fields use default_factory; allow 1s tolerance for
        # independent datetime.now() calls in the same constructor.
        assert abs((t.created_at - t.updated_at).total_seconds()) < 1

    def test_timestamps_set_on_update(self, store):
        t = create_task(store, "goal")
        time.sleep(0.01)
        t.mark_started()
        store.update(t)
        got = get_task(store, t.id)
        assert got.updated_at > t.created_at
        assert got.started_at is not None

    def test_metadata_preserved_across_transitions(self, store):
        t = create_task(store, "goal", metadata={"key": "val", "num": 42})
        t.mark_started()
        store.update(t)
        got = get_task(store, t.id)
        assert got.metadata == {"key": "val", "num": 42}

    def test_metadata_preserved_on_complete(self, store):
        t = create_task(store, "goal", metadata={"track": "test"})
        t.mark_completed("result")
        store.update(t)
        got = get_task(store, t.id)
        assert got.metadata == {"track": "test"}
        assert got.result == "result"


class TestApprovalBypassPrevention(_StoreFixture):
    def test_cannot_approve_non_waiting_task(self, store):
        # A task in a non-WAITING_APPROVAL state cannot be resumed
        t = create_task(store, "goal")
        complete_task(store, t.id, "done")
        with pytest.raises(_InvalidTransitionError):
            resume_task(store, t.id)

    def test_cannot_resume_completed_task(self, store):
        t = create_task(store, "goal")
        complete_task(store, t.id, "done")
        with pytest.raises(_InvalidTransitionError):
            resume_task(store, t.id)

    def test_cannot_resume_failed_task(self, store):
        t = create_task(store, "goal")
        fail_task(store, t.id, "boom")
        with pytest.raises(_InvalidTransitionError):
            resume_task(store, t.id)

    def test_cannot_resume_cancelled_task(self, store):
        t = create_task(store, "goal")
        cancel_task(store, t.id)
        with pytest.raises(_InvalidTransitionError):
            resume_task(store, t.id)

    def test_approval_request_id_stored_in_metadata(self, store):
        t = create_task(store, "goal")
        t.mark_started()
        store.update(t)
        set_waiting_approval(store, t.id, "req-123")
        got = get_task(store, t.id)
        assert got.metadata.get("approval_request_id") == "req-123"

    def test_approval_pause_is_persistent(self, store):
        t = create_task(store, "goal")
        t.mark_started()
        store.update(t)
        set_waiting_approval(store, t.id, "req-456")
        s2 = _TaskStore(db_path=store.db_path)
        recovered = s2.get(t.id)
        assert recovered is not None
        assert recovered.status == TaskStatus.WAITING_APPROVAL
        assert recovered.metadata.get("approval_request_id") == "req-456"
        try:
            s2.close()
        except AttributeError:
            pass

    def test_direct_status_manipulation_blocked(self, store):
        # After a task reaches a terminal state in the DB, its in-memory
        # representation must still reject invalid transitions.
        t2 = create_task(store, "goal2")
        t2.mark_completed("done")
        store.update(t2)
        # Re-fetch to get the persisted terminal state
        recovered = get_task(store, t2.id)
        assert recovered.status == TaskStatus.COMPLETED
        with pytest.raises(_InvalidTransitionError):
            recovered.mark_started()
        with pytest.raises(_InvalidTransitionError):
            recovered.mark_failed("x")


class TestSQLSafety(_StoreFixture):
    def test_sql_injection_in_goal(self, store):
        malicious_goals = [
            "'; DROP TABLE tasks; --",
            "test' OR '1'='1",
            "test\"; DELETE FROM tasks; --",
        ]
        for goal in malicious_goals:
            t = create_task(store, goal)
            got = get_task(store, t.id)
            assert got is not None
            assert got.goal == goal

    def test_sql_injection_in_metadata(self, store):
        malicious_meta = {
            "key": "'; DROP TABLE tasks; --",
            "value": "test' OR '1'='1",
        }
        t = create_task(store, "goal", metadata=malicious_meta)
        got = get_task(store, t.id)
        assert got is not None
        assert got.metadata == malicious_meta

    def test_sql_injection_in_task_list_filter(self, store):
        create_task(store, "goal1")
        create_task(store, "goal2")
        # Pass a valid TaskStatus — the filter must use parameterized SQL
        tasks = list_tasks(store, status=TaskStatus.PENDING)
        assert isinstance(tasks, list)
        assert len(tasks) == 2


class TestRecoveryScenarios(_StoreFixture):
    def test_recovery_pending_tasks_after_restart(self, store):
        create_task(store, "task1")
        create_task(store, "task2", priority=2)
        s2 = _TaskStore(db_path=store.db_path)
        pending = get_pending_tasks(s2)
        assert len(pending) == 2
        assert pending[0].priority >= pending[1].priority
        try:
            s2.close()
        except AttributeError:
            pass

    def test_recovery_running_tasks_after_restart(self, store):
        t = create_task(store, "running_task")
        t.mark_started()
        store.update(t)
        s2 = _TaskStore(db_path=store.db_path)
        recoverable = get_recoverable_tasks(s2)
        assert len(recoverable) == 1
        assert recoverable[0].status == TaskStatus.RUNNING
        try:
            s2.close()
        except AttributeError:
            pass

    def test_recovery_waiting_approval_tasks_after_restart(self, store):
        t = create_task(store, "approval_task")
        t.mark_started()
        store.update(t)
        set_waiting_approval(store, t.id, "req-789")
        s2 = _TaskStore(db_path=store.db_path)
        recoverable = get_recoverable_tasks(s2)
        assert len(recoverable) == 1
        assert recoverable[0].status == TaskStatus.WAITING_APPROVAL
        assert recoverable[0].metadata.get("approval_request_id") == "req-789"
        try:
            s2.close()
        except AttributeError:
            pass

    def test_completed_tasks_not_recoverable(self, store):
        t = create_task(store, "done_task")
        complete_task(store, t.id, "result")
        recoverable = get_recoverable_tasks(store)
        assert len(recoverable) == 0

    def test_cancelled_tasks_not_recoverable(self, store):
        t = create_task(store, "cancelled_task")
        cancel_task(store, t.id)
        recoverable = get_recoverable_tasks(store)
        assert len(recoverable) == 0

    def test_failed_tasks_not_recoverable(self, store):
        t = create_task(store, "failed_task")
        fail_task(store, t.id, "error")
        recoverable = get_recoverable_tasks(store)
        assert len(recoverable) == 0

    def test_restart_with_mixed_states(self, store):
        t1 = create_task(store, "pending1")
        t2 = create_task(store, "pending2", priority=2)
        t3 = create_task(store, "running")
        t3.mark_started()
        store.update(t3)
        t4 = create_task(store, "approval")
        t4.mark_started()
        store.update(t4)
        set_waiting_approval(store, t4.id, "req-1")
        t5 = create_task(store, "completed")
        complete_task(store, t5.id, "done")
        t6 = create_task(store, "failed")
        fail_task(store, t6.id, "err")
        t7 = create_task(store, "cancelled")
        cancel_task(store, t7.id)

        s2 = _TaskStore(db_path=store.db_path)
        recoverable = get_recoverable_tasks(s2)
        statuses = {t.status for t in recoverable}
        assert TaskStatus.RUNNING in statuses
        assert TaskStatus.WAITING_APPROVAL in statuses
        assert TaskStatus.PENDING in statuses

        all_tasks = list_tasks(s2)
        terminal_statuses = {
            t.status for t in all_tasks
            if t.status in (TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED)
        }
        for ts in terminal_statuses:
            assert ts not in {t.status for t in recoverable}

        try:
            s2.close()
        except AttributeError:
            pass



def test_task_store_constructor_defaults_to_platform_data_directory(tmp_path, monkeypatch):
    from elara.paths import get_data_dir
    from elara.tasks.repository import TaskStore

    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path / "persistent"))
    store = TaskStore()
    assert store.db_path == get_data_dir() / "tasks.db"
