"""Task repository — SQLite persistence with parameterized SQL."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone, timedelta
from pathlib import Path
from typing import Any

from elara.tasks.models import Task, TaskStatus, is_valid_transition
from elara.paths import get_data_dir


class TaskStore:
    """SQLite-backed task repository with atomic status transitions."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else get_data_dir() / "tasks.db"
        if db_path is None:
            from elara.data_migration import migrate_legacy_database_candidates

            migrate_legacy_database_candidates(
                self.db_path,
                (
                    Path.cwd() / "data" / "tasks.db",
                    Path(__file__).resolve().parents[3] / "data" / "tasks.db",
                ),
            )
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
                    metadata TEXT NOT NULL DEFAULT '{}',
                    owner_id TEXT
                )
            """)
            conn.execute("""
                            CREATE TABLE IF NOT EXISTS schedules (
                                id TEXT PRIMARY KEY,
                                name TEXT,
                                task_template TEXT NOT NULL,
                                cron_expression TEXT NOT NULL,
                                enabled INTEGER NOT NULL DEFAULT 1,
                                proactive INTEGER NOT NULL DEFAULT 0,
                                chat_id TEXT,
                                created_at TEXT NOT NULL,
                                updated_at TEXT NOT NULL,
                                last_run_at TEXT,
                                next_run_at TEXT,
                                owner_id TEXT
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
            # Backward-compatible migration for databases created before ownership.
            task_columns = {row["name"] for row in conn.execute("PRAGMA table_info(tasks)")}
            if "owner_id" not in task_columns:
                conn.execute("ALTER TABLE tasks ADD COLUMN owner_id TEXT")
            schedule_columns = {row["name"] for row in conn.execute("PRAGMA table_info(schedules)")}
            if "owner_id" not in schedule_columns:
                conn.execute("ALTER TABLE schedules ADD COLUMN owner_id TEXT")

            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_tasks_owner_status
                ON tasks(owner_id, status)
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_schedules_owner
                ON schedules(owner_id)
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
                    started_at, completed_at, result, error, metadata, owner_id)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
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
                    task.owner_id,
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

    def get_for_owner(self, task_id: str, owner_id: str) -> Task | None:
        """Fetch only a task belonging to the authenticated account."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM tasks WHERE id = ? AND owner_id = ?",
                (task_id, owner_id),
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

    def list_for_owner(
        self,
        owner_id: str,
        status: TaskStatus | None = None,
        priority_min: int | None = None,
        priority_max: int | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Task]:
        """List a user's tasks in SQL before pagination; legacy NULL rows stay private."""
        query = "SELECT * FROM tasks WHERE owner_id = ?"
        params: list[Any] = [owner_id]
        if status is not None:
            query += " AND status = ?"
            params.append(status.value)
        if priority_min is not None:
            query += " AND priority >= ?"
            params.append(priority_min)
        if priority_max is not None:
            query += " AND priority <= ?"
            params.append(priority_max)
        query += " ORDER BY priority DESC, created_at ASC LIMIT ? OFFSET ?"
        params.extend([limit, offset])
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [_row_to_task(row) for row in rows]

    def count_recoverable_for_owner(self, owner_id: str) -> int:
        """Count only this account's tasks eligible for restart recovery."""
        with self._connect() as conn:
            row = conn.execute(
                """SELECT COUNT(*) FROM tasks
                   WHERE owner_id = ?
                     AND status IN ('pending', 'running', 'waiting_approval')""",
                (owner_id,),
            ).fetchone()
        return int(row[0]) if row else 0

    def count_for_owner(
        self,
        owner_id: str,
        status: TaskStatus | None = None,
        priority_min: int | None = None,
        priority_max: int | None = None,
    ) -> int:
        query = "SELECT COUNT(*) FROM tasks WHERE owner_id = ?"
        params: list[Any] = [owner_id]
        if status is not None:
            query += " AND status = ?"
            params.append(status.value)
        if priority_min is not None:
            query += " AND priority >= ?"
            params.append(priority_min)
        if priority_max is not None:
            query += " AND priority <= ?"
            params.append(priority_max)
        with self._connect() as conn:
            row = conn.execute(query, params).fetchone()
        return int(row[0]) if row else 0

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

    def create_schedule(
            self, schedule_id: str, task_template: str,
            cron_expression: str, name: str | None = None,
            proactive: bool = False, chat_id: str | None = None,
            owner_id: str | None = None,
        ) -> None:
            with self._connect() as conn:
                now = datetime.now(timezone.utc)
                conn.execute(
                    """INSERT INTO schedules
                       (id, name, task_template, cron_expression, enabled, proactive, chat_id,
                        created_at, updated_at, last_run_at, next_run_at, owner_id)
                       VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?, NULL, NULL, ?)""",
                    (
                        schedule_id,
                        name,
                        task_template,
                        cron_expression,
                        1 if proactive else 0,
                        chat_id,
                        _fmt(now),
                        _fmt(now),
                        owner_id,
                    ),
                )
                conn.commit()

    def get_schedule_for_owner(
        self, schedule_id: str, owner_id: str
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM schedules WHERE id = ? AND owner_id = ?",
                (schedule_id, owner_id),
            ).fetchone()
        return _row_to_schedule(row) if row else None

    def list_schedules_for_owner(
        self, owner_id: str, enabled_only: bool = True
    ) -> list[dict[str, Any]]:
        query = "SELECT * FROM schedules WHERE owner_id = ?"
        params: list[Any] = [owner_id]
        if enabled_only:
            query += " AND enabled = 1"
        query += " ORDER BY created_at DESC"
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [_row_to_schedule(row) for row in rows]

    def update_schedule_for_owner(
        self, schedule_id: str, owner_id: str, **changes: Any
    ) -> dict[str, Any] | None:
        allowed = {
            "name": "name",
            "task_template": "task_template",
            "cron_expression": "cron_expression",
            "enabled": "enabled",
            "proactive": "proactive",
            "chat_id": "chat_id",
        }
        sets: list[str] = []
        params: list[Any] = []
        for key, column in allowed.items():
            value = changes.get(key)
            if value is not None:
                sets.append(f"{column} = ?")
                params.append((1 if value else 0) if key in {"enabled", "proactive"} else value)
        if sets:
            sets.append("updated_at = ?")
            params.append(_fmt(datetime.now(timezone.utc)))
            params.extend([schedule_id, owner_id])
            with self._connect() as conn:
                conn.execute(
                    f"UPDATE schedules SET {', '.join(sets)} WHERE id = ? AND owner_id = ?",
                    params,
                )
                conn.commit()
        return self.get_schedule_for_owner(schedule_id, owner_id)

    def delete_schedule_for_owner(self, schedule_id: str, owner_id: str) -> bool:
        with self._connect() as conn:
            result = conn.execute(
                "DELETE FROM schedules WHERE id = ? AND owner_id = ?",
                (schedule_id, owner_id),
            ).rowcount
            conn.commit()
        return result > 0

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
            self, schedule_id: str,
            name: str | None = None,
            task_template: str | None = None,
            cron_expression: str | None = None,
            enabled: bool | None = None,
            proactive: bool | None = None,
            chat_id: str | None = None,
            last_run_at: datetime | None = None,
            next_run_at: datetime | None = None,
        ) -> dict[str, Any] | None:
            with self._connect() as conn:
                now = datetime.now(timezone.utc)
                sets: list[str] = []
                params: list[Any] = []

                if name is not None:
                    sets.append("name = ?")
                    params.append(name)
                if task_template is not None:
                    sets.append("task_template = ?")
                    params.append(task_template)
                if cron_expression is not None:
                    sets.append("cron_expression = ?")
                    params.append(cron_expression)
                if enabled is not None:
                    sets.append("enabled = ?")
                    params.append(1 if enabled else 0)
                if proactive is not None:
                    sets.append("proactive = ?")
                    params.append(1 if proactive else 0)
                if chat_id is not None:
                    sets.append("chat_id = ?")
                    params.append(chat_id)
                if last_run_at is not None:
                    sets.append("last_run_at = ?")
                    params.append(_fmt(last_run_at))
                if next_run_at is not None:
                    sets.append("next_run_at = ?")
                    params.append(_fmt(next_run_at))

                if sets:
                    sets.append("updated_at = ?")
                    params.append(_fmt(now))
                    params.append(schedule_id)

                    conn.execute(
                        f"UPDATE schedules SET {', '.join(sets)} WHERE id = ?",
                        params,
                    )
                    conn.commit()

                row = conn.execute(
                    "SELECT * FROM schedules WHERE id = ?", (schedule_id,)
                ).fetchone()
            return _row_to_schedule(row) if row else None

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
                    _fmt(now), _fmt(now),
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
        cooldown_seconds: int | None = None,
        max_per_window: int | None = None,
        window_seconds: int | None = None,
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            now = datetime.now(timezone.utc)
            sets: list[str] = []
            params: list[Any] = []

            if enabled is not None:
                sets.append("enabled = ?")
                params.append(1 if enabled else 0)
            if cooldown_seconds is not None:
                sets.append("cooldown_seconds = ?")
                params.append(cooldown_seconds)
            if max_per_window is not None:
                sets.append("max_per_window = ?")
                params.append(max_per_window)
            if window_seconds is not None:
                sets.append("window_seconds = ?")
                params.append(window_seconds)

            if sets:
                sets.append("updated_at = ?")
                params.append(_fmt(now))
                params.append(trigger_id)

                conn.execute(
                    f"UPDATE triggers SET {', '.join(sets)} WHERE id = ?",
                    params,
                )
                conn.commit()

            row = conn.execute(
                "SELECT * FROM triggers WHERE id = ?", (trigger_id,)
            ).fetchone()
        return _row_to_trigger(row) if row else None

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
        self,
        trigger_id: str,
    ) -> tuple[bool, datetime | None]:
        """Return whether a trigger may fire under its cooldown."""
        trigger = self.get_trigger(trigger_id)
        if trigger is None:
            return False, None

        last_fired = self.get_last_fired_at(trigger_id)
        cooldown_seconds = int(trigger.get("cooldown_seconds", 0) or 0)

        if last_fired is None or cooldown_seconds <= 0:
            return True, last_fired

        now = datetime.now(timezone.utc)
        elapsed = (now - last_fired).total_seconds()
        return elapsed >= cooldown_seconds, last_fired

    def check_trigger_rate_limit(
        self,
        trigger_id: str,
        window_seconds: int,
        max_per_window: int,
    ) -> bool:
        """Return whether another event may fire within the rate window."""
        if window_seconds <= 0 or max_per_window <= 0:
            return True

        events = self.get_recent_events(
            trigger_id,
            window_seconds,
            limit=max_per_window,
        )
        return len(events) < max_per_window

    def get_recent_events(
        self, trigger_id: str, window_seconds: int, limit: int = 100
    ) -> list[dict[str, Any]]:
        with self._connect() as conn:
            since = _fmt(
                datetime.now(timezone.utc)
                - timedelta(seconds=window_seconds)
            )
            rows = conn.execute(
                """SELECT * FROM trigger_events
                   WHERE trigger_id = ? AND created_at >= ?
                   ORDER BY created_at DESC LIMIT ?""",
                (trigger_id, since, limit),
            ).fetchall()
        return [_row_to_trigger_event(row) for row in rows]

    def get_last_fired_at(self, trigger_id: str) -> datetime | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT lastTriggered_at FROM triggers WHERE id = ?",
                (trigger_id,),
            ).fetchone()
        return _parse(row[0]) if row and row[0] else None

    def set_last_fired_at(self, trigger_id: str) -> None:
        with self._connect() as conn:
            now = datetime.now(timezone.utc)
            conn.execute(
                "UPDATE triggers SET lastTriggered_at = ?, updated_at = ? WHERE id = ?",
                (_fmt(now), _fmt(now), trigger_id),
            )
            conn.commit()

    # ── Recovery helpers ───────────────────────────────────────

    def get_recoverable_tasks(self) -> list[Task]:
        """Get tasks that need recovery after restart.

        Returns tasks in PENDING, RUNNING, or WAITING_APPROVAL states.
        Terminal states (COMPLETED, FAILED, CANCELLED) are excluded.
        """
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT * FROM tasks
                   WHERE status IN ('pending', 'running', 'waiting_approval')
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
        owner_id=row["owner_id"] if "owner_id" in row.keys() else None,
    )


def _row_to_schedule(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "task_template": row["task_template"],
        "owner_id": row["owner_id"] if "owner_id" in row.keys() else None,
        "cron_expression": row["cron_expression"],
        "enabled": bool(row["enabled"]),
        "proactive": bool(row["proactive"]) if "proactive" in row.keys() else False,
        "chat_id": row["chat_id"] if "chat_id" in row.keys() else None,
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


def _row_to_trigger_event(row: sqlite3.Row) -> dict[str, Any]:
    import json

    return {
        "id": row["id"],
        "trigger_id": row["trigger_id"],
        "event_type": row["event_type"],
        "event_data": (
            json.loads(row["event_data"]) if row["event_data"] else {}
        ),
        "created_at": datetime.fromisoformat(row["created_at"]),
    }


def _parse(dt_str: str | None) -> datetime | None:
    if dt_str is None:
        return None
    return datetime.fromisoformat(dt_str)
