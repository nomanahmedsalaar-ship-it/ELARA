"""Execution checkpoint system for durable task recovery.

Provides checkpoint save/restore, restart recovery, bounded retries,
and duplicate-action protection for the autonomous execution engine.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4


@dataclass
class ExecutionCheckpoint:
    """A durable checkpoint of execution state."""
    id: str = field(default_factory=lambda: uuid4().hex)
    task_id: str = ""
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    current_step_index: int = 0
    current_step_id: str | None = None
    completed_step_ids: list[str] = field(default_factory=list)
    results: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    attempt_count: int = 0
    idempotency_key: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "task_id": self.task_id,
            "timestamp": self.timestamp.isoformat(),
            "current_step_index": self.current_step_index,
            "current_step_id": self.current_step_id,
            "completed_step_ids": self.completed_step_ids,
            "results": self.results,
            "metadata": self.metadata,
            "attempt_count": self.attempt_count,
            "idempotency_key": self.idempotency_key,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ExecutionCheckpoint":
        return cls(
            id=data["id"],
            task_id=data["task_id"],
            timestamp=datetime.fromisoformat(data["timestamp"]),
            current_step_index=data.get("current_step_index", 0),
            current_step_id=data.get("current_step_id"),
            completed_step_ids=data.get("completed_step_ids", []),
            results=data.get("results", {}),
            metadata=data.get("metadata", {}),
            attempt_count=data.get("attempt_count", 0),
            idempotency_key=data.get("idempotency_key"),
        )


class CheckpointStore:
    """SQLite-backed checkpoint persistence."""

    def __init__(self, db_path: str | Path = "data/checkpoints.db") -> None:
        import sqlite3
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self):
        import sqlite3
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        conn = self._connect()
        try:
            conn.execute("PRAGMA journal_mode=DELETE")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS checkpoints (
                    id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    current_step_index INTEGER NOT NULL DEFAULT 0,
                    current_step_id TEXT,
                    completed_step_ids TEXT NOT NULL DEFAULT '[]',
                    results TEXT NOT NULL DEFAULT '{}',
                    metadata TEXT NOT NULL DEFAULT '{}',
                    attempt_count INTEGER NOT NULL DEFAULT 0,
                    idempotency_key TEXT
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_checkpoints_task
                ON checkpoints(task_id)
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_checkpoints_idempotency
                ON checkpoints(idempotency_key)
            """)
            conn.commit()
        finally:
            conn.close()

    def save(self, checkpoint: ExecutionCheckpoint) -> None:
        """Save or update a checkpoint."""
        conn = self._connect()
        try:
            conn.execute(
                """INSERT OR REPLACE INTO checkpoints
                   (id, task_id, timestamp, current_step_index, current_step_id,
                    completed_step_ids, results, metadata, attempt_count, idempotency_key)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    checkpoint.id,
                    checkpoint.task_id,
                    checkpoint.timestamp.isoformat(),
                    checkpoint.current_step_index,
                    checkpoint.current_step_id,
                    json.dumps(checkpoint.completed_step_ids),
                    json.dumps(checkpoint.results),
                    json.dumps(checkpoint.metadata),
                    checkpoint.attempt_count,
                    checkpoint.idempotency_key,
                ),
            )
            conn.commit()
        finally:
            conn.close()

    def get_latest(self, task_id: str) -> ExecutionCheckpoint | None:
        """Get the latest checkpoint for a task."""
        conn = self._connect()
        try:
            row = conn.execute(
                """SELECT * FROM checkpoints
                   WHERE task_id = ?
                   ORDER BY timestamp DESC
                   LIMIT 1""",
                (task_id,),
            ).fetchone()
        finally:
            conn.close()
        if row is None:
            return None
        return self._row_to_checkpoint(row)

    def get_by_idempotency_key(self, key: str) -> ExecutionCheckpoint | None:
        """Check if an action with this idempotency key was already executed."""
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT * FROM checkpoints WHERE idempotency_key = ?",
                (key,),
            ).fetchone()
        finally:
            conn.close()
        if row is None:
            return None
        return self._row_to_checkpoint(row)

    def delete(self, task_id: str) -> None:
        """Delete all checkpoints for a task."""
        conn = self._connect()
        try:
            conn.execute("DELETE FROM checkpoints WHERE task_id = ?", (task_id,))
            conn.commit()
        finally:
            conn.close()

    def get_recoverable_tasks(self) -> list[str]:
        """Get task IDs that have checkpoints (potentially interrupted)."""
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT DISTINCT task_id FROM checkpoints"
            ).fetchall()
        finally:
            conn.close()
        return [row["task_id"] for row in rows]

    @staticmethod
    def _row_to_checkpoint(row) -> ExecutionCheckpoint:
        return ExecutionCheckpoint(
            id=row["id"],
            task_id=row["task_id"],
            timestamp=datetime.fromisoformat(row["timestamp"]),
            current_step_index=row["current_step_index"],
            current_step_id=row["current_step_id"],
            completed_step_ids=json.loads(row["completed_step_ids"]),
            results=json.loads(row["results"]),
            metadata=json.loads(row["metadata"]),
            attempt_count=row["attempt_count"],
            idempotency_key=row["idempotency_key"],
        )


class RetryPolicy:
    """Bounded retry with exponential backoff."""

    def __init__(
        self,
        max_retries: int = 3,
        base_delay_seconds: float = 1.0,
        max_delay_seconds: float = 60.0,
        backoff_multiplier: float = 2.0,
    ) -> None:
        self.max_retries = max_retries
        self.base_delay = base_delay_seconds
        self.max_delay = max_delay_seconds
        self.backoff_multiplier = backoff_multiplier

    def get_delay(self, attempt: int) -> float:
        """Get delay for a given attempt number (0-indexed)."""
        delay = self.base_delay * (self.backoff_multiplier ** attempt)
        return min(delay, self.max_delay)

    def should_retry(self, attempt: int) -> bool:
        """Check if another retry is allowed."""
        return attempt < self.max_retries

    def execute_with_retry(self, func, *args, **kwargs) -> Any:
        """Execute a function with bounded retries."""
        last_error = None
        for attempt in range(self.max_retries + 1):
            try:
                return func(*args, **kwargs)
            except Exception as exc:
                last_error = exc
                if attempt < self.max_retries:
                    delay = self.get_delay(attempt)
                    time.sleep(delay)
        raise last_error


class ExecutionMonitor:
    """Monitors execution progress with heartbeat tracking."""

    def __init__(self) -> None:
        self._heartbeats: dict[str, datetime] = {}
        self._progress: dict[str, dict[str, Any]] = {}

    def heartbeat(self, task_id: str) -> None:
        """Record a heartbeat for a task."""
        self._heartbeats[task_id] = datetime.now(timezone.utc)

    def update_progress(
        self,
        task_id: str,
        current_step: int,
        total_steps: int,
        status: str = "running",
    ) -> None:
        """Update progress for a task."""
        self._progress[task_id] = {
            "current_step": current_step,
            "total_steps": total_steps,
            "status": status,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }

    def get_progress(self, task_id: str) -> dict[str, Any] | None:
        """Get progress for a task."""
        return self._progress.get(task_id)

    def is_alive(self, task_id: str, timeout_seconds: float = 300.0) -> bool:
        """Check if a task is still alive (heartbeat within timeout)."""
        last_heartbeat = self._heartbeats.get(task_id)
        if last_heartbeat is None:
            return False
        elapsed = (datetime.now(timezone.utc) - last_heartbeat).total_seconds()
        return elapsed < timeout_seconds

    def get_stale_tasks(self, timeout_seconds: float = 300.0) -> list[str]:
        """Get tasks that have gone stale (no heartbeat)."""
        stale = []
        now = datetime.now(timezone.utc)
        for task_id, last_heartbeat in self._heartbeats.items():
            elapsed = (now - last_heartbeat).total_seconds()
            if elapsed > timeout_seconds:
                stale.append(task_id)
        return stale


class DuplicateActionGuard:
    """Prevents duplicate execution of the same action."""

    def __init__(self) -> None:
        self._executed_keys: set[str] = set()

    def generate_key(self, action: str, target: str, arguments: dict | None = None) -> str:
        """Generate an idempotency key for an action."""
        import hashlib
        key_data = f"{action}:{target}:{json.dumps(arguments or {}, sort_keys=True)}"
        return hashlib.sha256(key_data.encode()).hexdigest()[:32]

    def is_duplicate(self, key: str) -> bool:
        """Check if an action was already executed."""
        return key in self._executed_keys

    def mark_executed(self, key: str) -> None:
        """Mark an action as executed."""
        self._executed_keys.add(key)

    def check_and_mark(self, key: str) -> bool:
        """Check if duplicate; if not, mark as executed. Returns True if OK to proceed."""
        if self.is_duplicate(key):
            return False
        self.mark_executed(key)
        return True
