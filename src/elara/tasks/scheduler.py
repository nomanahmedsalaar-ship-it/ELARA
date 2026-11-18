"""Task scheduler — periodic task creation from cron schedules."""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import Any

from elara.tasks.models import Task, TaskStatus
from elara.tasks.repository import TaskStore
from elara.tasks.service import create_task


class CronParseException(Exception):
    """Raised when a cron expression cannot be parsed."""


def parse_cron(cron_expression: str) -> dict[str, Any]:
    """Parse a 5-field cron expression (min hour dom mon dow).

    Returns a dict with parsed fields. Raises CronParseException on invalid input.
    """
    parts = cron_expression.strip().split()
    if len(parts) != 5:
        raise CronParseException(
            f"Cron expression must have exactly 5 fields, got {len(parts)}"
        )

    def parse_field(field: str, min_val: int, max_val: int) -> list[int]:
        values: list[int] = []

        if field == "*":
            return list(range(min_val, max_val + 1))

        if "/" in field:
            range_part, step = field.split("/")
            step_val = int(step)
            if step_val < 1:
                raise CronParseException(f"Invalid step value: {step}")
            if range_part == "*":
                start, end = min_val, max_val
            elif "-" in range_part:
                start, end = range_part.split("-")
                start, end = int(start), int(end)
            else:
                start = min_val
                end = max_val
            return list(range(start, end + 1, step_val))

        if "-" in field:
            start, end = field.split("-")
            start, end = int(start), int(end)
            if start < min_val or end > max_val:
                raise CronParseException(
                    f"Field value out of range: {field}"
                )
            return list(range(start, end + 1))

        if "," in field:
            for part in field.split(","):
                values.extend(
                    parse_field(part.strip(), min_val, max_val)
                )
            return list(set(values))

        val = int(field)
        if val < min_val or val > max_val:
            raise CronParseException(
                f"Field value out of range: {field}"
            )
        return [val]

    minute_values = parse_field(parts[0], 0, 59)
    hour_values = parse_field(parts[1], 0, 23)
    dom_values = parse_field(parts[2], 1, 31)
    month_values = parse_field(parts[3], 1, 12)
    dow_values = parse_field(parts[4], 0, 6)

    return {
        "minute": minute_values,
        "hour": hour_values,
        "dom": dom_values,
        "month": month_values,
        "dow": dow_values,
    }


def matches_cron(dt: datetime, parsed: dict[str, Any]) -> bool:
    """Check if a datetime matches a parsed cron expression."""
    return (
        dt.minute in parsed["minute"]
        and dt.hour in parsed["hour"]
        and dt.day in parsed["dom"]
        and dt.month in parsed["month"]
        and (dt.weekday() + 1) % 7 in parsed["dow"]
    )


class TaskScheduler:
    """Periodically checks for due cron schedules and creates tasks."""

    def __init__(
        self,
        store: TaskStore,
        poll_interval_seconds: float = 60.0,
    ) -> None:
        self.store = store
        self.poll_interval = poll_interval_seconds
        self._running = False
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """Start the scheduler background thread."""
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(
            target=self._run_loop, daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        """Stop the scheduler."""
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=5.0)

    def _run_loop(self) -> None:
        while self._running:
            try:
                self._check_and_dispatch()
            except Exception:
                pass
            self._sleep()

    def _sleep(self) -> None:
        import time
        for _ in range(int(self.poll_interval * 10)):
            if not self._running:
                return
            time.sleep(0.1)

    def _check_and_dispatch(self) -> None:
        """Check all enabled schedules and create tasks for due ones."""
        schedules = self.store.list_schedules(enabled_only=True)
        now = datetime.now(timezone.utc)

        for sched in schedules:
            try:
                self._dispatch_schedule(sched, now)
            except Exception:
                pass

    def _dispatch_schedule(
            self, schedule: dict[str, Any], now: datetime
        ) -> None:
            """Dispatch a single schedule if it's due."""
            if schedule["next_run_at"] is not None:
                next_run = datetime.fromisoformat(
                    schedule["next_run_at"]
                )
                if next_run > now:
                    return

            # Create the task from the template
            proactive = schedule.get("proactive", False)
            chat_id = schedule.get("chat_id")
            metadata = {}
            if proactive and chat_id:
                metadata["action_type"] = "push_message"
                metadata["chat_id"] = chat_id
                # The task_template contains the message to send
                goal = f"push_message:{chat_id}:{schedule['task_template']}"
            else:
                goal = schedule["task_template"]

            task = create_task(
                self.store,
                goal=goal,
                priority=0,
                metadata=metadata,
            )

            # Update schedule state
            self.store.update_schedule(
                schedule_id=schedule["id"],
                last_run_at=now,
                next_run_at=now,  # Will be recalculated on next check
            )
