"""Typed domain events and the publish/subscribe event bus.

The event system is the communication backbone of the Core Intelligence &
Orchestration layer. Publishers emit immutable domain events; subscribers
register handlers for event types (and optionally for sources) and react.

Phase 3 adds:
- ``AgentMoved``: agent position changed on the Agent Town (real UI/drag/system
  event; the 3D scene renders only events that actually arrive).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable

__all__ = [
    "DomainEvent",
    "EventBus",
    "TaskEvent",
    "TaskCreated",
    "TaskStarted",
    "TaskCompleted",
    "TaskFailed",
    "TaskCancelled",
    "TaskWaitingApproval",
    "PlanBuilt",
    "StepCompleted",
    "StepFailed",
    "StepStarted",
    "PlanReplanned",
    "VerificationFailed",
    "ApprovalRequested",
    "ApprovalGranted",
    "ApprovalDenied",
    "ExecutionError",
    "RecoveryAttempted",
    "AgentMoved",
    "get_event_bus",
    "EventBusRegistry",
]


@dataclass(frozen=True, kw_only=True)
class DomainEvent:
    """An immutable, timestamped domain event emitted by the runtime."""

    event_type: str
    source: str
    message: str
    severity: str = "info"
    timestamp: datetime | None = None
    metadata: dict | None = None

    def __post_init__(self) -> None:
        if not self.event_type.strip():
            raise ValueError("event_type cannot be empty")
        if not self.source.strip():
            raise ValueError("source cannot be empty")
        if not self.message.strip():
            raise ValueError("message cannot be empty")
        if self.timestamp is None:
            object.__setattr__(self, "timestamp", datetime.now(timezone.utc))
        if self.metadata is None:
            object.__setattr__(self, "metadata", {})


# ---------------------------------------------------------------------------
# Task lifecycle events
# ---------------------------------------------------------------------------

@dataclass(frozen=True, kw_only=True)
class TaskEvent(DomainEvent):
    task_id: str
    goal: str | None = None
    previous_status: str | None = None


@dataclass(frozen=True, kw_only=True)
class TaskCreated(TaskEvent):
    event_type: str = "task.created"


@dataclass(frozen=True, kw_only=True)
class TaskStarted(TaskEvent):
    event_type: str = "task.started"


@dataclass(frozen=True, kw_only=True)
class TaskCompleted(TaskEvent):
    event_type: str = "task.completed"
    result: str | None = None


@dataclass(frozen=True, kw_only=True)
class TaskFailed(TaskEvent):
    event_type: str = "task.failed"
    error: str | None = None


@dataclass(frozen=True, kw_only=True)
class TaskCancelled(TaskEvent):
    event_type: str = "task.cancelled"


@dataclass(frozen=True, kw_only=True)
class TaskWaitingApproval(TaskEvent):
    event_type: str = "task.waiting_approval"


# ---------------------------------------------------------------------------
# Execution events
# ---------------------------------------------------------------------------

@dataclass(frozen=True, kw_only=True)
class ExecutionEvent(DomainEvent):
    plan_id: str | None = None
    step_id: str | None = None
    agent: str | None = None


@dataclass(frozen=True, kw_only=True)
class PlanBuilt(ExecutionEvent):
    event_type: str = "execution.plan_built"
    goal: str | None = None
    step_count: int = 0


@dataclass(frozen=True, kw_only=True)
class StepStarted(ExecutionEvent):
    event_type: str = "execution.step_started"
    tool: str | None = None


@dataclass(frozen=True, kw_only=True)
class StepCompleted(ExecutionEvent):
    event_type: str = "execution.step_completed"
    tool: str | None = None
    success: bool = True


@dataclass(frozen=True, kw_only=True)
class StepFailed(ExecutionEvent):
    event_type: str = "execution.step_failed"
    tool: str | None = None
    error: str | None = None
    replanned: bool = False


@dataclass(frozen=True, kw_only=True)
class PlanReplanned(ExecutionEvent):
    event_type: str = "execution.replanned"
    failed_step: str | None = None


@dataclass(frozen=True, kw_only=True)
class VerificationFailed(ExecutionEvent):
    event_type: str = "execution.verification_failed"
    reason: str | None = None


# ---------------------------------------------------------------------------
# Approval events
# ---------------------------------------------------------------------------

@dataclass(frozen=True, kw_only=True)
class ApprovalEvent(DomainEvent):
    request_id: str
    tool_name: str
    approved: bool | None = None


@dataclass(frozen=True, kw_only=True)
class ApprovalRequested(ApprovalEvent):
    event_type: str = "approval.requested"


@dataclass(frozen=True, kw_only=True)
class ApprovalGranted(ApprovalEvent):
    event_type: str = "approval.granted"


@dataclass(frozen=True, kw_only=True)
class ApprovalDenied(ApprovalEvent):
    event_type: str = "approval.denied"


# ---------------------------------------------------------------------------
# Error events
# ---------------------------------------------------------------------------

@dataclass(frozen=True, kw_only=True)
class ErrorEvent(DomainEvent):
    error: str
    source: str
    retry_count: int = 0
    recovery_attempted: bool = False


@dataclass(frozen=True, kw_only=True)
class ExecutionError(ErrorEvent):
    event_type: str = "error.execution"


@dataclass(frozen=True, kw_only=True)
class RecoveryAttempted(ErrorEvent):
    event_type: str = "error.recovery_attempted"


# ---------------------------------------------------------------------------
# Agent town events (Phase 3)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, kw_only=True)
class AgentMoved(DomainEvent):
    """Agent position changed on the Agent Town.

    Emitted by the API route that honours a position change (drag on the town
    map, or a system move). The 3D scene renders only events that actually
    arrive - no fabricated activity.
    """

    event_type: str = "agent.moved"
    agent_name: str = ""
    x: float = 0.0
    y: float = 0.0


# ---------------------------------------------------------------------------
# EventBus
# ---------------------------------------------------------------------------

EventBusSubscriber = Callable[[DomainEvent], None]
_HandlerRecord = tuple[EventBusSubscriber, str | None]


class EventBus:
    """Typed, source-filtered publish/subscribe event bus."""

    def __init__(self) -> None:
        self._handlers: dict[str, list[_HandlerRecord]] = {}
        self._subs: set[tuple[EventBusSubscriber, str, str | None]] = set()

    def subscribe(
        self,
        handler: EventBusSubscriber,
        event_type: str | None = None,
        source: str | None = None,
    ) -> None:
        key = (handler, event_type or "*", source)
        if key in self._subs:
            return
        self._subs.add(key)
        self._handlers.setdefault(event_type or "*", []).append((handler, source))

    def unsubscribe(
        self,
        handler: EventBusSubscriber,
        event_type: str | None = None,
        source: str | None = None,
    ) -> None:
        key = (handler, event_type or "*", source)
        self._subs.discard(key)
        etype = event_type or "*"
        records = self._handlers.get(etype)
        if records is not None:
            records[:] = [
                (h, s)
                for (h, s) in records
                if not (h is handler and s == source)
            ]

    def on(self, event_type: str) -> Callable[[EventBusSubscriber], EventBusSubscriber]:
        def wrapper(handler: EventBusSubscriber) -> EventBusSubscriber:
            self.subscribe(handler, event_type=event_type)
            return handler

        return wrapper

    def publish(self, event: DomainEvent) -> None:
        etype = event.event_type
        seen: set[EventBusSubscriber] = set()
        for handler, source_filter in list(self._handlers.get(etype, [])):
            if source_filter is not None and event.source != source_filter:
                continue
            if handler in seen:
                continue
            seen.add(handler)
            self._safe_call(handler, event)
        for handler, source_filter in list(self._handlers.get("*", [])):
            if source_filter is not None and event.source != source_filter:
                continue
            if handler in seen:
                continue
            seen.add(handler)
            self._safe_call(handler, event)

    @property
    def handler_count(self) -> int:
        return sum(len(v) for v in self._handlers.values())

    def handlers_for(self, event_type: str) -> list[EventBusSubscriber]:
        return [h for (h, _s) in self._handlers.get(event_type, [])]

    def clear(self) -> None:
        self._handlers.clear()
        self._subs.clear()

    @staticmethod
    def _safe_call(handler: EventBusSubscriber, event: DomainEvent) -> None:
        try:
            handler(event)
        except Exception:
            import sys
            import traceback

            tid = getattr(handler, "__name__", repr(handler))
            print(
                f"[elara.events.EventBus] WARNING: handler {tid} "
                f"failed for {event.event_type}: {event.message}",
                file=sys.stderr,
            )
            traceback.print_exc()


class EventBusRegistry:
    """Own independent event buses for authenticated account identities.

    The registry deliberately does not fall back to the process-wide bus:
    callers must provide a non-empty owner ID, preventing accidental
    cross-account publication through a shared default.
    """

    def __init__(self) -> None:
        import threading

        self._lock = threading.RLock()
        self._buses: dict[str, EventBus] = {}

    def for_owner(self, owner_id: str) -> EventBus:
        if not isinstance(owner_id, str) or not owner_id.strip():
            raise ValueError("Authenticated owner ID is required")
        owner = owner_id.strip().lower()
        with self._lock:
            bus = self._buses.get(owner)
            if bus is None:
                bus = EventBus()
                self._buses[owner] = bus
            return bus

    def remove_owner(self, owner_id: str) -> bool:
        owner = str(owner_id).strip().lower()
        if not owner:
            raise ValueError("Authenticated owner ID is required")
        with self._lock:
            bus = self._buses.pop(owner, None)
        if bus is None:
            return False
        bus.clear()
        return True

    def owner_count(self) -> int:
        with self._lock:
            return len(self._buses)


# Module-level singleton convenience, wired by ElaraCore / API server.
_bus: EventBus | None = None


def get_event_bus() -> EventBus:
    global _bus
    if _bus is None:
        _bus = EventBus()
    return _bus


def set_event_bus(bus: EventBus | None) -> None:
    global _bus
    _bus = bus
