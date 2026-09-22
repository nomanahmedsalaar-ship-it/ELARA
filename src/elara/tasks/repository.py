"""Task repository — SQLite persistence with parameterized SQL."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from elara.tasks.models import Task, TaskStatus, is_valid_transition


class TaskStore:
    """SQLite-backed task repository with atomic status transitions."""

    def __init__(self, db_path: str | Path = "data/tasks.db") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS tasks (
                    id TEXT PRIMARY KEY,
                    goal TEXT NOT NULL,
                    status TEXT NOT NULL,
                    priority INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    started_at TEXT,
                    completed_at TEXT,
                    result TEXT,
                    error TEXT,
                    metadata TEXT NOT NULL DEFAULT '{}'
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS schedules (
                    id TEXT PRIMARY KEY,
                    task_template TEXT NOT NULL,
                    cron_expression TEXT NOT NULL,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    last_run_at TEXT,
                    next_run_at TEXT
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS triggers (
                    id TEXT PRIMARY KEY,
                    trigger_type TEXT NOT NULL,
                    config TEXT NOT NULL,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    cooldown_seconds INTEGER NOT NULL DEFAULT 0,
                    max_per_window INTEGER NOT NULL DEFAULT 0,
                    window_seconds INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    lastTriggered_at TEXT
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS trigger_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    trigger_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    event_data TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_tasks_status
                ON tasks(status)
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_schedules_next_run
                ON schedules(next_run_at)
            """)

    # ── Task CRUD ──────────────────────────────────────────────

    def create(self, task: Task) -> Task:
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO tasks
                   (id, goal, status, priority, created_at, updated_at,
                    started_at, completed_at, result, error, metadata)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    task.id,
                    task.goal,
                    task.status.value,
                    task.priority,
                    _fmt(task.created_at),
                    _fmt(task.updated_at),
                    _fmt(task.started_at),
                    _fmt(task.completed_at),
                    task.result,
                    task.error,
                    _fmt_json(task.metadata),
                ),
            )
            conn.commit()
        return task

    def get(self, task_id: str) -> Task | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM tasks WHERE id = ?", (task_id,)
            ).fetchone()
        return _row_to_task(row) if row else None

    def list(
        self,
        status: TaskStatus | None = None,
        priority_min: int | None = None,
        priority_max: int | None = None,
        limit: int = 100,
    ) -> list[Task]:
        with self._connect() as conn:
            query = "SELECT * FROM tasks WHERE 1=1"
            params: list[Any] = []

            if status is not None:
                query += " AND status = ?"
                params.append(status.value)

            if priority_min is not None:
                query += " AND priority >= ?"
                params.append(priority_min)

            if priority_max is not None:
                query += " AND priority <= ?"
                params.append(priority_max)

            query += " ORDER BY priority DESC, created_at ASC LIMIT ?"
            params.append(limit)

            rows = conn.execute(query, params).fetchall()

        return [_row_to_task(row) for row in rows]

    def update(self, task: Task) -> Task:
        with self._connect() as conn:
            conn.execute(
                """UPDATE tasks SET
                   goal = ?, status = ?, priority = ?,
                   updated_at = ?, started_at = ?, completed_at = ?,
                   result = ?, error = ?, metadata = ?
                   WHERE id = ?""",
                (
                    task.goal,
                    task.status.value,
                    task.priority,
                    _fmt(task.updated_at),
                    _fmt(task.started_at),
                    _fmt(task.completed_at),
                    task.result,
                    task.error,
                    _fmt_json(task.metadata),
                    task.id,
                ),
            )
            conn.commit()
        return task

    def delete(self, task_id: str) -> bool:
        with self._connect() as conn:
            result = conn.execute(
                "DELETE FROM tasks WHERE id = ?", (task_id,)
            ).rowcount
            conn.commit()
        return result > 0

    def claim_pending_task(
        self, priority_min: int = 0
    ) -> Task | None:
        """Atomically claim the highest-priority pending task."""
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute(
                    """SELECT * FROM tasks
                       WHERE status = 'pending'
                         AND priority >= ?
                       ORDER BY priority DESC, created_at ASC
                       LIMIT 1""",
                    (priority_min,),
                ).fetchone()

                if row is None:
                    conn.execute("ROLLBACK")
                    return None

                task = _row_to_task(row)
                now = datetime.now(timezone.utc)
                task.mark_started()

                conn.execute(
                    """UPDATE tasks SET
                       status = ?, started_at = ?, updated_at = ?,
                       metadata = ?
                       WHERE id = ?""",
                    (
                    task.status.value,
                    _fmt(task.started_at),
                    _fmt(task.updated_at),
                    _fmt_json(task.metadata),
                    task.id,
                ),
                )
                conn.execute("COMMIT")
                return task
            except Exception:
                conn.execute("ROLLBACK")
                raise

    # ── Schedule CRUD ──────────────────────────────────────────

    def create_schedule(self, schedule_id: str, task_template: str,
                        cron_expression: str) -> None:
        with self._connect() as conn:
            now = datetime.now(timezone.utc)
            conn.execute(
                """INSERT INTO schedules
                   (id, task_template, cron_expression, enabled,
                    created_at, updated_at, last_run_at, next_run_at)
                   VALUES (?, ?, ?, 1, ?, ?, NULL, NULL)""",
                (schedule_id, task_template, cron_expression,
                 _fmt(now)),
            )
            conn.commit()

    def get_schedule(self, schedule_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM schedules WHERE id = ?",
                (schedule_id,),
            ).fetchone()
        return _row_to_schedule(row) if row else None

    def list_schedules(self, enabled_only: bool = True) -> list[dict[str, Any]]:
        with self._connect() as conn:
            query = "SELECT * FROM schedules WHERE 1=1"
            if enabled_only:
                query += " AND enabled = 1"
            rows = conn.execute(query).fetchall()
        return [_row_to_schedule(row) for row in rows]

    def update_schedule(
        self, schedule_id: str, enabled: bool | None = None,
        last_run_at: datetime | None = None,
        next_run_at: datetime | None = None,
    ) -> None:
        with self._connect() as conn:
            sets: list[str] = []
            params: list[Any] = []

            if enabled is not None:
                sets.append("enabled = ?")
                params.append(1 if enabled else 0)

            if last_run_at is not None:
                sets.append("last_run_at = ?")
                params.append(_fmt(last_run_at))

            if next_run_at is not None:
                sets.append("next_run_at = ?")
                params.append(_fmt(next_run_at))

            if sets:
                sets.append("updated_at = ?")
                params.append(_fmt(datetime.now(timezone.utc)))
                params.append(schedule_id)

                conn.execute(
                    f"UPDATE schedules SET {', '.join(sets)} WHERE id = ?",
                    params,
                )
                conn.commit()

    def delete_schedule(self, schedule_id: str) -> bool:
        with self._connect() as conn:
            result = conn.execute(
                "DELETE FROM schedules WHERE id = ?",
                (schedule_id,),
            ).rowcount
            conn.commit()
        return result > 0

    # ── Trigger CRUD ───────────────────────────────────────────

    def create_trigger(
        self, trigger_id: str, trigger_type: str, config: dict[str, Any],
        cooldown_seconds: int = 0, max_per_window: int = 0,
        window_seconds: int = 0,
    ) -> None:
        with self._connect() as conn:
            now = datetime.now(timezone.utc)
            conn.execute(
                """INSERT INTO triggers
                   (id, trigger_type, config, enabled, cooldown_seconds,
                    max_per_window, window_seconds, created_at, updated_at,
                    lastTriggered_at)
                   VALUES (?, ?, ?, 1, ?, ?, ?, ?, ?, NULL)""",
                (
                    trigger_id, trigger_type, _fmt_json(config),
                    cooldown_seconds, max_per_window, window_seconds,
                    _fmt(now),
                ),
            )
            conn.commit()

    def get_trigger(self, trigger_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM triggers WHERE id = ?", (trigger_id,)
            ).fetchone()
        return _row_to_trigger(row) if row else None

    def list_triggers(self, enabled_only: bool = True) -> list[dict[str, Any]]:
        with self._connect() as conn:
            query = "SELECT * FROM triggers WHERE 1=1"
            if enabled_only:
                query += " AND enabled = 1"
            rows = conn.execute(query).fetchall()
        return [_row_to_trigger(row) for row in rows]

    def update_trigger(
        self, trigger_id: str, enabled: bool | None = None,
        lastTriggered_at: datetime | None = None,
    ) -> None:
        with self._connect() as conn:
            sets: list[str] = []
            params: list[Any] = []

            if enabled is not None:
                sets.append("enabled = ?")
                params.append(1 if enabled else 0)

            if lastTriggered_at is not None:
                sets.append("lastTriggered_at = ?")
                params.append(_fmt(lastTriggered_at))

            if sets:
                sets.append("updated_at = ?")
                params.append(_fmt(datetime.now(timezone.utc)))
                params.append(trigger_id)

                conn.execute(
                    f"UPDATE triggers SET {', '.join(sets)} WHERE id = ?",
                    params,
                )
                conn.commit()

    def delete_trigger(self, trigger_id: str) -> bool:
        with self._connect() as conn:
            result = conn.execute(
                "DELETE FROM triggers WHERE id = ?", (trigger_id,)
            ).rowcount
            conn.commit()
        return result > 0

    def record_trigger_event(
        self, trigger_id: str, event_type: str, event_data: dict[str, Any]
    ) -> int:
        with self._connect() as conn:
            now = datetime.now(timezone.utc)
            cursor = conn.execute(
                """INSERT INTO trigger_events
                   (trigger_id, event_type, event_data, created_at)
                   VALUES (?, ?, ?, ?)""",
                (
                    trigger_id, event_type, _fmt_json(event_data),
                    _fmt(now),
                ),
            )
            conn.commit()
            return cursor.lastrowid

    def check_trigger_cooldown(
        self, trigger_id: str
    ) -> tuple[bool, datetime | None]:
        """Check if trigger is within cooldown period.

        Returns (can_fire, last_fired_at).
        """
        with self._connect() as conn:
            row = conn.execute(
                "SELECT lastTriggered_at FROM triggers WHERE id = ?",
                (trigger_id,),
            ).fetchone()

        if row is None or row["lastTriggered_at"] is None:
            return True, None

        last = datetime.fromisoformat(row["lastTriggered_at"])
        return False, last

    def check_trigger_rate_limit(
        self, trigger_id: str, window_seconds: int, max_per_window: int
    ) -> bool:
        """Check if trigger is within rate limit window.

        Returns True if allowed, False if limit exceeded.
        """
        if max_per_window <= 0 or window_seconds <= 0:
            return True

        with self._connect() as conn:
            now = datetime.now(timezone.utc)
            window_start = now.timestamp() - window_seconds

            count = conn.execute(
                """SELECT COUNT(*) FROM trigger_events
                   WHERE trigger_id = ? AND created_at >= ?""",
                (trigger_id, _fmt(datetime.fromtimestamp(window_start))),
            ).fetchone()[0]

        return count < max_per_window

    # ── Recovery helpers ───────────────────────────────────────

    def get_recoverable_tasks(self) -> list[Task]:
        """Get tasks that need recovery after restart."""
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT * FROM tasks
                   WHERE status IN ('running', 'waiting_approval')
                   ORDER BY priority DESC, created_at ASC"""
            ).fetchall()
        return [_row_to_task(row) for row in rows]

    def get_pending_tasks(self, priority_min: int = 0) -> list[Task]:
        """Get all pending tasks ordered by priority."""
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT * FROM tasks
                   WHERE status = 'pending' AND priority >= ?
                   ORDER BY priority DESC, created_at ASC""",
                (priority_min,),
            ).fetchall()
        return [_row_to_task(row) for row in rows]


# ── Helpers ──────────────────────────────────────────────────────

def _fmt(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return dt.isoformat()


def _fmt_json(obj: Any) -> str:
    import json
    return json.dumps(obj, default=_json_serializer)


def _json_serializer(obj: Any) -> Any:
    if isinstance(obj, datetime):
        return obj.isoformat()
    return str(obj)


def _row_to_task(row: sqlite3.Row) -> Task:
    import json
    return Task(
        id=row["id"],
        goal=row["goal"],
        status=TaskStatus(row["status"]),
        priority=row["priority"],
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
        started_at=(
            datetime.fromisoformat(row["started_at"])
            if row["started_at"]
            else None
        ),
        completed_at=(
            datetime.fromisoformat(row["completed_at"])
            if row["completed_at"]
            else None
        ),
        result=row["result"],
        error=row["error"],
        metadata=json.loads(row["metadata"]) if row["metadata"] else {},
    )


def _row_to_schedule(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "task_template": row["task_template"],
        "cron_expression": row["cron_expression"],
        "enabled": bool(row["enabled"]),
        "created_at": datetime.fromisoformat(row["created_at"]),
        "updated_at": datetime.fromisoformat(row["updated_at"]),
        "last_run_at": (
            datetime.fromisoformat(row["last_run_at"])
            if row["last_run_at"]
            else None
        ),
        "next_run_at": (
            datetime.fromisoformat(row["next_run_at"])
            if row["next_run_at"]
            else None
        ),
    }


def _row_to_trigger(row: sqlite3.Row) -> dict[str, Any]:
    import json
    return {
        "id": row["id"],
        "trigger_type": row["trigger_type"],
        "config": json.loads(row["config"]) if row["config"] else {},
        "enabled": bool(row["enabled"]),
        "cooldown_seconds": row["cooldown_seconds"],
        "max_per_window": row["max_per_window"],
        "window_seconds": row["window_seconds"],
        "created_at": datetime.fromisoformat(row["created_at"]),
        "updated_at": datetime.fromisoformat(row["updated_at"]),
        "lastTriggered_at": (
            datetime.fromisoformat(row["lastTriggered_at"])
            if row["lastTriggered_at"]
            else None
        ),
    }
