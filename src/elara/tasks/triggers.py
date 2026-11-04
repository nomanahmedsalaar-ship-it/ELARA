"""Event trigger system — creates tasks from memory/health/file events."""

from __future__ import annotations

import threading
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from elara.tasks.models import Task, TaskStatus
from elara.tasks.repository import TaskStore
from elara.tasks.service import create_task


class TriggerConfigError(Exception):
    """Raised when trigger configuration is invalid."""


class TriggerLoopDetected(Exception):
    """Raised when a trigger loop is detected."""


# ── Trigger Registry ─────────────────────────────────────────────

class TriggerRegistry:
    """Registry for event triggers that create tasks."""

    def __init__(self, store: TaskStore) -> None:
        self.store = store
        self._triggers: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()

    def register(
        self,
        trigger_id: str,
        trigger_type: str,
        config: dict[str, Any],
        cooldown_seconds: int = 0,
        max_per_window: int = 0,
        window_seconds: int = 0,
    ) -> None:
        """Register a new trigger."""
        self._validate_trigger_config(trigger_type, config)
        self.store.create_trigger(
            trigger_id=trigger_id,
            trigger_type=trigger_type,
            config=config,
            cooldown_seconds=cooldown_seconds,
            max_per_window=max_per_window,
            window_seconds=window_seconds,
        )
        with self._lock:
            self._triggers[trigger_id] = {
                "trigger_type": trigger_type,
                "config": config,
                "cooldown_seconds": cooldown_seconds,
                "max_per_window": max_per_window,
                "window_seconds": window_seconds,
                "enabled": True,
            }

    def unregister(self, trigger_id: str) -> bool:
        """Remove a trigger."""
        with self._lock:
            if trigger_id in self._triggers:
                del self._triggers[trigger_id]
        return self.store.delete_trigger(trigger_id)

    def enable(self, trigger_id: str) -> bool:
        """Enable a trigger."""
        with self._lock:
            if trigger_id in self._triggers:
                self._triggers[trigger_id]["enabled"] = True
        return self.store.update_trigger(trigger_id, enabled=True)

    def disable(self, trigger_id: str) -> bool:
        """Disable a trigger."""
        with self._lock:
            if trigger_id in self._triggers:
                self._triggers[trigger_id]["enabled"] = False
        return self.store.update_trigger(trigger_id, enabled=False)

    def get(self, trigger_id: str) -> dict[str, Any] | None:
        """Get trigger configuration."""
        with self._lock:
            return self._triggers.get(trigger_id)

    def list(self, enabled_only: bool = True) -> list[dict[str, Any]]:
        """List all triggers."""
        return self.store.list_triggers(enabled_only=enabled_only)

    def _validate_trigger_config(
        self, trigger_type: str, config: dict[str, Any]
    ) -> None:
        """Validate trigger configuration based on type."""
        if trigger_type == "memory":
            if "pattern" not in config or not isinstance(config["pattern"], str):
                raise TriggerConfigError(
                    "Memory trigger requires 'pattern' string in config"
                )

        elif trigger_type == "health":
            if "component" not in config or not isinstance(
                config["component"], str
            ):
                raise TriggerConfigError(
                    "Health trigger requires 'component' string in config"
                )

        elif trigger_type == "file":
            if "path" not in config or not isinstance(config["path"], str):
                raise TriggerConfigError(
                    "File trigger requires 'path' string in config"
                )
            if "event_types" not in config or not isinstance(
                config["event_types"], list
            ):
                raise TriggerConfigError(
                    "File trigger requires 'event_types' list in config"
                )

        else:
            raise TriggerConfigError(
                f"Unknown trigger type: {trigger_type}"
            )

    # ── Dispatch ────────────────────────────────────────────────

    def dispatch_event(
        self,
        trigger_type: str,
        event_data: dict[str, Any],
    ) -> Task | None:
        """Dispatch an event to matching triggers and create tasks.

        Implements cooldown, rate limiting, and loop protection.
        Returns the created task, or None if no triggers fired.
        """
        candidates = self.list(enabled_only=True)
        now = datetime.now(timezone.utc)
        created_tasks: list[Task] = []

        for trigger in candidates:
            if trigger["trigger_type"] != trigger_type:
                continue

            trigger_id = trigger["id"]

            # Cooldown check
            if trigger["cooldown_seconds"] > 0:
                can_fire, last_fired = self.store.check_trigger_cooldown(
                    trigger_id
                )
                if not can_fire:
                    continue

            # Rate limit check
            if (trigger["max_per_window"] > 0
                    and trigger["window_seconds"] > 0):
                if not self.store.check_trigger_rate_limit(
                    trigger_id,
                    trigger["window_seconds"],
                    trigger["max_per_window"],
                ):
                    continue

            # Match check
            if not self._matches_trigger(
                trigger, trigger_type, event_data
            ):
                continue

            # Loop protection — check if we're already processing
            # a task derived from this trigger chain
            if not self._check_loop_protection(trigger_id, now):
                continue

            # Create the task
            task = self._create_trigger_task(
                trigger, trigger_type, event_data
            )
            created_tasks.append(task)

            # Record the event for rate limiting
            self.store.record_trigger_event(
                trigger_id=trigger_id,
                event_type=trigger_type,
                event_data=event_data,
            )

            # Update last triggered time for cooldown
            self.store.set_last_fired_at(trigger_id)

        if created_tasks:
            return created_tasks[0]
        return None

    def _matches_trigger(
        self,
        trigger: dict[str, Any],
        event_type: str,
        event_data: dict[str, Any],
    ) -> bool:
        """Check if an event matches a trigger's configuration."""
        config = trigger["config"]

        if event_type == "memory":
            pattern = config.get("pattern", "")
            content = event_data.get("content", "").lower()
            return pattern.lower() in content

        elif event_type == "health":
            component = config.get("component", "")
            return event_data.get("component") == component

        elif event_type == "file":
            event_types = config.get("event_types", [])
            return event_data.get("event_type") in event_types

        return False

    def _check_loop_protection(
        self, trigger_id: str, now: datetime
    ) -> bool:
        """Check if firing this trigger would create a loop.

        Simple heuristic: if the trigger was fired within the last
        30 seconds and we already have a task from this trigger,
        suppress the duplicate.
        """
        trigger = self.store.get_trigger(trigger_id)
        if trigger is None:
            return True

        last_fired = trigger.get("lastTriggered_at")
        if last_fired is None:
            return True

        if isinstance(last_fired, datetime):
            last_dt = last_fired
        else:
            last_dt = datetime.fromisoformat(last_fired)
        elapsed = (now - last_dt).total_seconds()

        # If fired within 5 seconds, check for duplicates
        if elapsed < 5.0:
            pending = self.store.get_pending_tasks()
            for task in pending:
                trigger_source = task.metadata.get("trigger_id")
                if trigger_source == trigger_id:
                    return False

        return True

    def _create_trigger_task(
        self,
        trigger: dict[str, Any],
        event_type: str,
        event_data: dict[str, Any],
    ) -> Task:
        """Create a task from a trigger match."""
        config = trigger["config"]
        trigger_id = trigger["id"]

        # Build the task goal from trigger config
        if event_type == "memory":
            goal = (
                f"Respond to memory event: "
                f"{event_data.get('content', '')[:200]}"
            )
        elif event_type == "health":
            goal = (
                f"Investigate health issue in component: "
                f"{config.get('component', 'unknown')}"
            )
        elif event_type == "file":
            goal = (
                f"Process file event: "
                f"{event_data.get('event_type', 'unknown')} on "
                f"{event_data.get('path', '')}"
            )
        else:
            goal = f"Handle {event_type} event"

        task = create_task(
            self.store,
            goal=goal,
            priority=0,
            metadata={
                "trigger_id": trigger_id,
                "trigger_type": event_type,
                "event_data": event_data,
            },
        )
        return task


# ── Trigger Engine (Polling) ─────────────────────────────────────

class TriggerEngine:
    """Polls for events and dispatches them to triggers."""

    def __init__(
        self,
        registry: TriggerRegistry,
        poll_interval_seconds: float = 5.0,
    ) -> None:
        self.registry = registry
        self.poll_interval = poll_interval_seconds
        self._running = False
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(
            target=self._run_loop, daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=5.0)

    def _run_loop(self) -> None:
        while self._running:
            try:
                self._poll_events()
            except Exception:
                pass
            self._sleep()

    def _sleep(self) -> None:
        import time
        for _ in range(int(self.poll_interval * 10)):
            if not self._running:
                return
            time.sleep(0.1)

    def _poll_events(self) -> None:
        """Poll for pending events and dispatch them.

        In the current implementation, events are pushed explicitly
        via dispatch_event(). This method is a placeholder for future
        event sources (e.g., file system watchers, health monitors).
        """
        pass

    def dispatch(
        self,
        trigger_type: str,
        event_data: dict[str, Any],
    ) -> Task | None:
        """Public API to dispatch an event to triggers."""
        return self.registry.dispatch_event(trigger_type, event_data)
