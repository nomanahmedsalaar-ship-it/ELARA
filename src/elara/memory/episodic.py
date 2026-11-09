from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4
import threading

from elara.tasks.models import Task, TaskStatus


@dataclass
class EpisodicEvent:
    """A single episodic memory event - something that happened."""
    id: str = field(default_factory=lambda: uuid4().hex)
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    event_type: str = ""  # "task_started" | "task_completed" | "task_failed" | "approval_requested" | "approval_granted" | "tool_executed" | "custom"
    description: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
    related_task_id: str | None = None
    agent_name: str | None = None


class EpisodicMemory:
    """Episodic memory - chronological record of what happened."""

    def __init__(self, max_events: int = 10000) -> None:
        self.max_events = max_events
        self._events: list[EpisodicEvent] = []
        self._lock = threading.RLock()

    def record(
        self,
        event_type: str,
        description: str,
        metadata: dict[str, Any] | None = None,
        related_task_id: str | None = None,
        agent_name: str | None = None,
    ) -> EpisodicEvent:
        """Record an episodic event."""
        with self._lock:
            event = EpisodicEvent(
                event_type=event_type,
                description=description,
                metadata=metadata or {},
                related_task_id=related_task_id,
                agent_name=agent_name,
            )
            self._events.append(event)
            self._trim()
            return event

    def record_task_started(self, task: Task, agent_name: str | None = None) -> EpisodicEvent:
        return self.record(
            event_type="task_started",
            description=f"Task started: {task.goal}",
            related_task_id=task.id,
            agent_name=agent_name,
            metadata={"priority": task.priority},
        )

    def record_task_completed(self, task: Task, result: str | None = None, agent_name: str | None = None) -> EpisodicEvent:
        return self.record(
            event_type="task_completed",
            description=f"Task completed: {task.goal}" + (f" - {result}" if result else ""),
            related_task_id=task.id,
            agent_name=agent_name,
            metadata={"result": result},
        )

    def record_task_failed(self, task: Task, error: str, agent_name: str | None = None) -> EpisodicEvent:
        return self.record(
            event_type="task_failed",
            description=f"Task failed: {task.goal} - {error}",
            related_task_id=task.id,
            agent_name=agent_name,
            metadata={"error": error},
        )

    def record_approval_requested(self, task_id: str, approval_request_id: str, tool_name: str, target: str) -> EpisodicEvent:
        return self.record(
            event_type="approval_requested",
            description=f"Approval requested for {tool_name} on {target}",
            related_task_id=task_id,
            metadata={"approval_request_id": approval_request_id, "tool_name": tool_name, "target": target},
        )

    def record_approval_granted(self, task_id: str, approval_request_id: str, tool_name: str) -> EpisodicEvent:
        return self.record(
            event_type="approval_granted",
            description=f"Approval granted for {tool_name}",
            related_task_id=task_id,
            metadata={"approval_request_id": approval_request_id, "tool_name": tool_name},
        )

    def record_tool_executed(self, tool_name: str, arguments: dict, success: bool, result: str | None = None) -> EpisodicEvent:
        return self.record(
            event_type="tool_executed",
            description=f"Tool executed: {tool_name} - {'success' if success else 'failed'}",
            metadata={"tool_name": tool_name, "arguments": arguments, "success": success, "result": result},
        )

    def _trim(self) -> None:
        if len(self._events) > self.max_events:
            self._events = self._events[-self.max_events:]

    def get_events(
        self,
        event_type: str | None = None,
        related_task_id: str | None = None,
        agent_name: str | None = None,
        since: datetime | None = None,
        limit: int = 100,
    ) -> list[dict]:
        """Query episodic events with filters."""
        with self._lock:
            filtered = self._events

            if event_type:
                filtered = [e for e in filtered if e.event_type == event_type]
            if related_task_id:
                filtered = [e for e in filtered if e.related_task_id == related_task_id]
            if agent_name:
                filtered = [e for e in filtered if e.agent_name == agent_name]
            if since:
                filtered = [e for e in filtered if e.timestamp >= since]

            filtered.sort(key=lambda e: e.timestamp, reverse=True)
            return [self._event_to_dict(e) for e in filtered[:limit]]

    def get_recent(self, limit: int = 20) -> list[dict]:
        with self._lock:
            return [self._event_to_dict(e) for e in self._events[-limit:]]

    def _event_to_dict(self, event: EpisodicEvent) -> dict:
        return {
            "id": event.id,
            "timestamp": event.timestamp.isoformat(),
            "event_type": event.event_type,
            "description": event.description,
            "metadata": event.metadata,
            "related_task_id": event.related_task_id,
            "agent_name": event.agent_name,
        }

    def clear(self) -> None:
        with self._lock:
            self._events.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._events)