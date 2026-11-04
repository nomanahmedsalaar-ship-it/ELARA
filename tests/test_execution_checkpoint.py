import pytest
import tempfile
from pathlib import Path

from elara.tasks.checkpoint import (
    CheckpointStore,
    ExecutionCheckpoint,
    RetryPolicy,
    ExecutionMonitor,
    DuplicateActionGuard,
)


class TestExecutionCheckpoint:
    def test_checkpoint_creation(self) -> None:
        cp = ExecutionCheckpoint(
            task_id="task-123",
            current_step_index=2,
            current_step_id="step-3",
            completed_step_ids=["step-1", "step-2"],
        )
        assert cp.task_id == "task-123"
        assert cp.current_step_index == 2
        assert cp.current_step_id == "step-3"
        assert len(cp.completed_step_ids) == 2

    def test_checkpoint_to_dict_and_back(self) -> None:
        cp = ExecutionCheckpoint(
            task_id="task-456",
            current_step_index=1,
            current_step_id="step-2",
            completed_step_ids=["step-1"],
            metadata={"key": "value"},
            attempt_count=2,
            idempotency_key="abc123",
        )
        d = cp.to_dict()
        restored = ExecutionCheckpoint.from_dict(d)
        assert restored.task_id == cp.task_id
        assert restored.current_step_index == cp.current_step_index
        assert restored.attempt_count == cp.attempt_count
        assert restored.idempotency_key == cp.idempotency_key


class TestCheckpointStore:
    def test_save_and_get_latest(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = CheckpointStore(db_path=Path(tmpdir) / "test.db")
            cp = ExecutionCheckpoint(
                task_id="task-1",
                current_step_index=0,
            )
            store.save(cp)

            latest = store.get_latest("task-1")
            assert latest is not None
            assert latest.task_id == "task-1"
            assert latest.current_step_index == 0

    def test_get_latest_returns_most_recent(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = CheckpointStore(db_path=Path(tmpdir) / "test.db")

            cp1 = ExecutionCheckpoint(task_id="task-1", current_step_index=0)
            cp2 = ExecutionCheckpoint(task_id="task-1", current_step_index=5)
            store.save(cp1)
            store.save(cp2)

            latest = store.get_latest("task-1")
            assert latest is not None
            assert latest.current_step_index == 5

    def test_delete_checkpoints(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = CheckpointStore(db_path=Path(tmpdir) / "test.db")
            cp = ExecutionCheckpoint(task_id="task-1", current_step_index=0)
            store.save(cp)

            store.delete("task-1")
            assert store.get_latest("task-1") is None

    def test_get_recoverable_tasks(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = CheckpointStore(db_path=Path(tmpdir) / "test.db")
            store.save(ExecutionCheckpoint(task_id="task-1"))
            store.save(ExecutionCheckpoint(task_id="task-2"))

            recoverable = store.get_recoverable_tasks()
            assert "task-1" in recoverable
            assert "task-2" in recoverable

    def test_idempotency_key_lookup(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = CheckpointStore(db_path=Path(tmpdir) / "test.db")
            cp = ExecutionCheckpoint(
                task_id="task-1",
                idempotency_key="unique-key-123",
            )
            store.save(cp)

            found = store.get_by_idempotency_key("unique-key-123")
            assert found is not None
            assert found.task_id == "task-1"

            not_found = store.get_by_idempotency_key("nonexistent")
            assert not_found is None


class TestRetryPolicy:
    def test_should_retry(self) -> None:
        policy = RetryPolicy(max_retries=3)
        assert policy.should_retry(0) is True
        assert policy.should_retry(1) is True
        assert policy.should_retry(2) is True
        assert policy.should_retry(3) is False

    def test_get_delay_exponential_backoff(self) -> None:
        policy = RetryPolicy(base_delay_seconds=1.0, backoff_multiplier=2.0)
        assert policy.get_delay(0) == 1.0
        assert policy.get_delay(1) == 2.0
        assert policy.get_delay(2) == 4.0
        assert policy.get_delay(3) == 8.0

    def test_get_delay_capped_at_max(self) -> None:
        policy = RetryPolicy(base_delay_seconds=1.0, max_delay_seconds=5.0, backoff_multiplier=2.0)
        assert policy.get_delay(10) == 5.0

    def test_execute_with_retry_success(self) -> None:
        policy = RetryPolicy(max_retries=2, base_delay_seconds=0.01)
        call_count = [0]

        def success_func():
            call_count[0] += 1
            return "ok"

        result = policy.execute_with_retry(success_func)
        assert result == "ok"
        assert call_count[0] == 1

    def test_execute_with_retry_eventual_success(self) -> None:
        policy = RetryPolicy(max_retries=3, base_delay_seconds=0.01)
        call_count = [0]

        def flaky_func():
            call_count[0] += 1
            if call_count[0] < 3:
                raise ValueError("temporary failure")
            return "recovered"

        result = policy.execute_with_retry(flaky_func)
        assert result == "recovered"
        assert call_count[0] == 3

    def test_execute_with_retry_exhausted(self) -> None:
        policy = RetryPolicy(max_retries=2, base_delay_seconds=0.01)

        def always_fail():
            raise ValueError("permanent failure")

        with pytest.raises(ValueError, match="permanent failure"):
            policy.execute_with_retry(always_fail)


class TestExecutionMonitor:
    def test_heartbeat_and_is_alive(self) -> None:
        monitor = ExecutionMonitor()
        monitor.heartbeat("task-1")
        assert monitor.is_alive("task-1") is True

    def test_stale_detection(self) -> None:
        monitor = ExecutionMonitor()
        # No heartbeat recorded
        assert monitor.is_alive("task-unknown") is False

    def test_update_and_get_progress(self) -> None:
        monitor = ExecutionMonitor()
        monitor.update_progress("task-1", current_step=2, total_steps=5, status="running")
        progress = monitor.get_progress("task-1")
        assert progress is not None
        assert progress["current_step"] == 2
        assert progress["total_steps"] == 5
        assert progress["status"] == "running"

    def test_get_progress_unknown_task(self) -> None:
        monitor = ExecutionMonitor()
        assert monitor.get_progress("unknown") is None


class TestDuplicateActionGuard:
    def test_generate_key_deterministic(self) -> None:
        guard = DuplicateActionGuard()
        key1 = guard.generate_key("file_write", "/path/to/file", {"content": "hello"})
        key2 = guard.generate_key("file_write", "/path/to/file", {"content": "hello"})
        assert key1 == key2

    def test_generate_key_different_for_different_actions(self) -> None:
        guard = DuplicateActionGuard()
        key1 = guard.generate_key("file_write", "/path/a", {})
        key2 = guard.generate_key("file_write", "/path/b", {})
        assert key1 != key2

    def test_check_and_mark(self) -> None:
        guard = DuplicateActionGuard()
        key = guard.generate_key("test_action", "target", {})

        # First time should succeed
        assert guard.check_and_mark(key) is True
        # Second time should be blocked
        assert guard.check_and_mark(key) is False

    def test_is_duplicate(self) -> None:
        guard = DuplicateActionGuard()
        key = "test-key"
        assert guard.is_duplicate(key) is False
        guard.mark_executed(key)
        assert guard.is_duplicate(key) is True
