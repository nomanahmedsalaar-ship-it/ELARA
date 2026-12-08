"""Agent Town visual state model.

``AgentTown`` is a read-model: it only ever changes when a REAL event arrives on
the ``EventBus`` (task created, a step started/completed, an agent heartbeat,
an agent moved, the owner runtime started). Nothing the town renders is
fabricated activity: if no event fires, the town simply holds
``status: "idle"`` and no animation or entity is generated out of thin air.

This module is pure Python with no network IO - it is fully unit-testable and
runs on the HP ProBook 450 G4 (i5-7200U, 15GB RAM) alongside the rest of the
Python stack.
"""

from __future__ import annotations

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

from elara.events import (
    AgentMoved,
    DomainEvent,
    ExecutionEvent,
    StepCompleted,
    StepFailed,
    StepStarted,
    TaskCreated,
    TaskStarted,
    TaskCompleted,
    TaskFailed,
    get_event_bus,
)

__all__ = [
    "AgentKind",
    "AgentSnapshot",
    "AgentTown",
    "KindColor",
    "VisualEventType",
]

# Kinds used by the colony/air traffic model, plus a generic fallback.
# Only the kinds that already exist in the system can ever appear; new kinds
# are only added by events, never by this module.
AgentKind = str

# Frontend-friendly colour mapping (used by the PlayCanvas renderer).
# Out of range / unknown -> neutral slate.
_KIND_COLORS: dict[AgentKind, str] = {
    "scout": "#5cb77a",
    "executor": "#6e8ef7",
    "sensory": "#d4a843",
    "artisan": "#d95757",
    "quality": "#b359d1",
    "cortex": "#3fb6c8",
    "hippocampus": "#7a5af3",
    "creator": "#f0a040",
    "limb": "#5b9aa3",
    "generic": "#8b9ab5",
}

# Default radius per kind (World units) - scaled for the HP ProBook 450 G4
# integrated graphics; small, low-poly entities wherever possible.
_KIND_RADIUS: dict[AgentKind, float] = {
    "scout": 0.5,
    "executor": 0.7,
    "sensory": 0.6,
    "artisan": 0.7,
    "quality": 0.65,
    "cortex": 0.75,
    "hippocampus": 0.7,
    "creator": 0.7,
    "limb": 0.6,
    "generic": 0.6,
}

# Default position - centred, low impact.
_DEFAULT_POSITION: tuple[float, float, float] = (0.0, 0.0, 0.0)


# ---------------------------------------------------------------------------
# Snapshots (serialised for the WebSocket / REST layer)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class AgentSnapshot:
    """One agent entity in the town at a point in time."""

    id: str
    name: str
    kind: AgentKind
    status: str  # idle | running | completed | failed | moving
    x: float = 0.0
    y: float = 0.0
    last_event: str = ""
    last_event_at: str = ""
    highlight: bool = False
    radius: float = field(default_factory=lambda: _KIND_RADIUS.get("generic", 0.6))

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "kind": self.kind,
            "status": self.status,
            "x": round(self.x, 3),
            "y": round(self.y, 3),
            "z": 0.0,
            "last_event": self.last_event,
            "last_event_at": self.last_event_at,
            "highlight": self.highlight,
            "color": _KIND_COLORS.get(self.kind, _KIND_COLORS["generic"]),
            "radius": round(self.radius, 3),
        }


@dataclass(frozen=True)
class TownSnapshot:
    """Full Agent Town state payload served over /v1/visuals/live."""

    agents: tuple[AgentSnapshot, ...]
    active_tasks: tuple[dict[str, Any], ...]
    event_count: int
    updated_at: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "agents": [a.to_dict() for a in self.agents],
            "active_tasks": [dict(t) for t in self.active_tasks],
            "event_count": self.event_count,
            "updated_at": self.updated_at,
        }


# ---------------------------------------------------------------------------
# Event-driven state machine
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ActiveTask:
    task_id: str
    goal: str
    agent: str = ""
    status: str = "pending"
    started_at: str = ""
    completed_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "goal": self.goal,
            "agent": self.agent,
            "status": self.status,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
        }


@dataclass(frozen=True)
class EventLog:
    event_type: str
    source: str
    message: str
    timestamp: str
    severity: str = "info"

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_type": self.event_type,
            "source": self.source,
            "message": self.message,
            "timestamp": self.timestamp,
            "severity": self.severity,
        }


class AgentTown:
    """Event-driven Agent Town read-model.

    The town is seeded from a registry of known agents (name, role, kind).
    Live state is produced solely by ``handle_event`` calls driven by the
    EventBus. The handle_event table is the only place where a real event
    mutates visual state, which keeps the invariant:
    "every rendered 3D activity traces to a real system event".
    """

    def __init__(self, agents: list[dict[str, Any]] | None = None) -> None:
        self._agents: dict[str, AgentSnapshot] = {}
        self._active_tasks: dict[str, ActiveTask] = {}
        self._event_log: list[EventLog] = []
        self._event_count = 0
        self._updated_at: str = datetime.now(timezone.utc).isoformat()

        # Seed from the registered agent roster. If the roster is empty the
        # town starts empty; it is filled by runtime events.
        # Key by NAME (what events use), not ID.
        for a in (agents or []):
            name = a["name"]
            self._agents[name] = AgentSnapshot(
                id=a["id"],
                name=name,
                kind=a.get("kind", "generic"),
                status="idle",
                x=float(a.get("x", _DEFAULT_POSITION[0])),
                y=float(a.get("y", _DEFAULT_POSITION[1])),
                radius=_KIND_RADIUS.get(a.get("kind", "generic"), 0.6),
            )

        # Event-type -> handler table, bound to self once.
        self._handlers = {
            "task.created": self._on_task_created,
            "task.started": self._on_task_started,
            "task.completed": self._on_task_completed,
            "task.failed": self._on_task_failed,
            "execution.step_started": self._on_step_started,
            "execution.step_completed": self._on_step_completed,
            "execution.step_failed": self._on_step_failed,
            "agent.moved": self._on_agent_moved,
            "agent.started": self._on_agent_event,
            "agent.heartbeat": self._on_agent_event,
            "agent.completed": self._on_agent_event,
            "agent.failed": self._on_agent_event,
        }

    # -- public API ---------------------------------------------------------

    def sync_agents(self, agents: list[dict[str, Any]]) -> None:
        """Add newly registered agents without resetting live visual state."""
        for agent in agents:
            agent_id = str(agent.get("id", "")).strip()
            name = str(agent.get("name", "")).strip()
            if not agent_id or not name:
                continue
            existing_key = next(
                (
                    key for key, snapshot in self._agents.items()
                    if snapshot.id == agent_id or snapshot.name == name
                ),
                None,
            )
            if existing_key is not None:
                existing = self._agents[existing_key]
                if existing.id == agent_id:
                    # The initial visual seed may key agents by ID while
                    # AgentTown's constructor keys them by display name.
                    # Treat either representation as the same agent.
                    continue
                # A replacement agent with the same display name starts idle.
                self._agents.pop(existing_key, None)
            kind = str(agent.get("kind", "generic"))
            self._agents[name] = AgentSnapshot(
                id=agent_id,
                name=name,
                kind=kind,
                status=str(agent.get("status", "idle")),
                x=float(agent.get("x", _DEFAULT_POSITION[0])),
                y=float(agent.get("y", _DEFAULT_POSITION[1])),
                radius=_KIND_RADIUS.get(kind, 0.6),
            )
        self._updated_at = datetime.now(timezone.utc).isoformat()

    def handle_event(self, event: DomainEvent) -> None:
        """Apply ONE real domain event to the visual state.

        Only the event types listed below mutate anything; everything else
        (e.g. memory, approval, recovery events) is recorded as an observation
        but produces no visual activity. This is the single guard against
        fabricated activity.
        """
        self._event_count += 1
        self._updated_at = datetime.now(timezone.utc).isoformat()

        self._handle(event)

    # -- event handlers (real events only) ----------------------------------

    def _on_task_created(self, event: TaskCreated) -> None:
        existing = self._active_tasks.get(event.task_id)
        if existing is None:
            self._active_tasks[event.task_id] = ActiveTask(
                task_id=event.task_id,
                goal=event.goal or event.message,
                status="pending",
                started_at=self._updated_at,
            )
        self._highlight_agent(event, "running")

    def _on_task_started(self, event: TaskStarted) -> None:
        current = self._active_tasks.get(event.task_id)
        if current is not None:
            self._active_tasks[event.task_id] = ActiveTask(
                task_id=current.task_id,
                goal=current.goal,
                agent=current.agent,
                status="running",
                started_at=current.started_at or self._updated_at,
            )

    def _on_task_completed(self, event: TaskCompleted) -> None:
        current = self._active_tasks.get(event.task_id)
        if current is not None:
            self._active_tasks[event.task_id] = ActiveTask(
                task_id=current.task_id,
                goal=current.goal,
                agent=current.agent,
                status="completed",
                started_at=current.started_at,
                completed_at=self._updated_at,
            )

    def _on_task_failed(self, event: TaskFailed) -> None:
        current = self._active_tasks.get(event.task_id)
        if current is not None:
            self._active_tasks[event.task_id] = ActiveTask(
                task_id=current.task_id,
                goal=current.goal,
                agent=current.agent,
                status="failed",
                started_at=current.started_at,
                completed_at=self._updated_at,
            )

    def _on_step_started(self, event: StepStarted) -> None:
        # A real step running -> highlight the agent that owns it, if known.
        if event.agent:
            self._highlight_agent(event, "running")
        # Scatter a subtle "step pulse" in the town log only (no phantom
        # entities are created).
        self._event_log.append(
            EventLog(
                event_type=event.event_type,
                source=event.source,
                message=f"step '{event.tool or 'unknown'}' started",
                timestamp=self._updated_at,
                severity="fine",
            )
        )

    def _on_step_completed(self, event: StepCompleted) -> None:
        if event.agent:
            self._highlight_agent(event, "idle")
        self._event_log.append(
            EventLog(
                event_type=event.event_type,
                source=event.source,
                message=f"step '{event.tool or 'unknown'}' completed",
                timestamp=self._updated_at,
                severity="fine",
            )
        )

    def _on_step_failed(self, event: StepFailed) -> None:
        if event.agent:
            self._highlight_agent(event, "failed")
        self._event_log.append(
            EventLog(
                event_type=event.event_type,
                source=event.source,
                message=f"step '{event.tool or 'unknown'}' failed",
                timestamp=self._updated_at,
                severity="alert",
            )
        )

    def _on_agent_moved(self, event: AgentMoved) -> None:
        # Movement events from account APIs identify agents by stable ID;
        # older agent-runtime events may still use the display name.
        key = next(
            (
                candidate
                for candidate, snapshot in self._agents.items()
                if candidate == event.agent_name
                or snapshot.id == event.agent_name
                or snapshot.name == event.agent_name
            ),
            None,
        )
        if key is None:
            return
        snap = self._agents[key]
        self._agents[key] = AgentSnapshot(
            id=snap.id,
            name=snap.name,
            kind=snap.kind,
            status="moving",
            x=event.x,
            y=event.y,
            last_event="position updated",
            last_event_at=self._updated_at,
            highlight=False,
            radius=snap.radius,
        )

    def _on_agent_event(self, event: DomainEvent) -> None:
        """agent.started / agent.heartbeat / agent.completed / agent.failed."""
        agent_name = event.message.split(" ", 1)[0]  # "Scout-1 started" -> "Scout-1"
        snap = self._agents.get(agent_name)
        if snap is None:
            return
        if event.event_type == "agent.started":
            self._agents[agent_name] = AgentSnapshot(
                id=snap.id, name=snap.name, kind=snap.kind, status="running",
                x=snap.x, y=snap.y, last_event="started", last_event_at=self._updated_at,
                highlight=True, radius=snap.radius,
            )
        elif event.event_type == "agent.heartbeat":
            self._agents[agent_name] = AgentSnapshot(
                id=snap.id, name=snap.name, kind=snap.kind, status="running",
                x=snap.x, y=snap.y, last_event="heartbeat", last_event_at=self._updated_at,
                highlight=False, radius=snap.radius,
            )
        elif event.event_type == "agent.completed":
            self._agents[agent_name] = AgentSnapshot(
                id=snap.id, name=snap.name, kind=snap.kind, status="completed",
                x=snap.x, y=snap.y, last_event="completed", last_event_at=self._updated_at,
                highlight=False, radius=snap.radius,
            )
        elif event.event_type == "agent.failed":
            self._agents[agent_name] = AgentSnapshot(
                id=snap.id, name=snap.name, kind=snap.kind, status="failed",
                x=snap.x, y=snap.y, last_event="failed", last_event_at=self._updated_at,
                highlight=True, radius=snap.radius,
            )

    # -- queries ------------------------------------------------------------

    def snapshot(self) -> TownSnapshot:
        return TownSnapshot(
            agents=tuple(sorted(self._agents.values(), key=lambda a: a.name.lower())),
            active_tasks=tuple(
                t.to_dict() for t in sorted(self._active_tasks.values(), key=lambda t: t.task_id)
            ),
            event_count=self._event_count,
            updated_at=self._updated_at,
        )

    def active_tasks(self) -> tuple[ActiveTask, ...]:
        return tuple(sorted(self._active_tasks.values(), key=lambda t: t.task_id))

    def recent_events(self, limit: int = 20) -> tuple[EventLog, ...]:
        return tuple(self._event_log[-limit:])

    def clear(self) -> None:
        self._agents.clear()
        self._active_tasks.clear()
        self._event_log.clear()
        self._event_count = 0
        self._updated_at = datetime.now(timezone.utc).isoformat()

    # -- internals ----------------------------------------------------------

    def _handle(self, event: DomainEvent) -> None:
        """Dispatch to the handler registered for this event type."""
        handler = self._handlers.get(event.event_type)
        if handler is not None:
            handler(event)
        # Every event is observable in the event log - "observed" is not the
        # same as "rendered". Rendering is gated behind the explicit handlers
        # above only.
        self._event_log.append(
            EventLog(
                event_type=event.event_type,
                source=event.source,
                message=event.message,
                timestamp=self._updated_at,
                severity=event.severity,
            )
        )

    def _highlight_agent(self, event: DomainEvent, status: str) -> None:
        agent_name = getattr(event, "agent", None) or ""
        if not agent_name:
            return
        snap = self._agents.get(agent_name)
        if snap is None:
            return
        # Highlight only for active/error states; idle/completed clears highlight
        highlight = status in ("running", "failed")
        self._agents[agent_name] = AgentSnapshot(
            id=snap.id,
            name=snap.name,
            kind=snap.kind,
            status=status,
            x=snap.x,
            y=snap.y,
            last_event=event.event_type,
            last_event_at=self._updated_at,
            highlight=highlight,
            radius=snap.radius,
        )


# ---------------------------------------------------------------------------
# Small helpers (used by tests and the bridge)
# ---------------------------------------------------------------------------

def known_kinds() -> frozenset[AgentKind]:
    return frozenset(_KIND_COLORS.keys())


def kind_color(kind: AgentKind) -> str:
    return _KIND_COLORS.get(kind, _KIND_COLORS["generic"])
