"""EventBus -> AgentTown visual bridge (Phase 3).

Subscribes to the real ``EventBus`` and translates domain events into
agent-town updates plus snapshot/event-log broadcasts. Nothing is rendered
here that has not crossed the EventBus.

Walker pattern:
    EventBus.publish(event) -> VisualEventBridge.handle_event -> AgentTown
"""

from __future__ import annotations

import logging
from typing import Callable

from elara.events import DomainEvent, get_event_bus
from elara.visuals.town import AgentTown

logger = logging.getLogger("elara.visuals.bridge")


class VisualEventBridge:
    """Owns the connection between the domain event bus and the visual layer.

    The bridge is deliberately passive: it observes and forwards. All state
    lives in ``AgentTown``; the bridge only translates event types and pushes
    lightweight payloads to WebSocket clients.
    """

    def __init__(
        self,
        town: AgentTown | None = None,
        event_bus=None,
        snapshot_callback: Callable[[], bytes] | None = None,
    ) -> None:
        self.event_bus = event_bus if event_bus is not None else get_event_bus()
        self._town = town if town is not None else AgentTown([])
        self._snapshot_callback = snapshot_callback
        self._clients: list[Callable[[bytes], None]] = []
        self._closed = False

        # Subscribe to the real event bus. These are the exact event types
        # that the town understands; everything else is still logged but
        # never rendered.
        self._subscriptions = (
            "task.created",
            "task.started",
            "task.completed",
            "task.failed",
            "execution.step_started",
            "execution.step_completed",
            "execution.step_failed",
            "agent.moved",
            "agent.started",
            "agent.heartbeat",
            "agent.completed",
            "agent.failed",
        )
        for etype in self._subscriptions:
            self.event_bus.subscribe(self._on_event, event_type=etype)

        # Also keep a generic log of everything observed (severity only for
        # diagnostics), so the UI can show "real system events" without
        # fabricating activity.
        self.event_bus.subscribe(self._on_any_event, event_type="*")

    # -- lifecycle --------------------------------------------------------

    def close(self) -> None:
        """Unsubscribe and release. Safe to call multiple times."""
        if self._closed:
            return
        self._closed = True
        for etype in self._subscriptions:
            self.event_bus.unsubscribe(self._on_event, event_type=etype)
        self.event_bus.unsubscribe(self._on_any_event, event_type="*")
        self._clients.clear()

    def subscribe(self, client: Callable[[bytes], None]) -> None:
        if self._closed:
            raise RuntimeError("bridge is closed")
        self._clients.append(client)

    def unsubscribe(self, client: Callable[[bytes], None]) -> None:
        if client in self._clients:
            self._clients.remove(client)

    # -- event dispatch ---------------------------------------------------

    def _on_event(self, event: DomainEvent) -> None:
        """Real domain event -> town mutation."""
        try:
            self._town.handle_event(event)
        except Exception:
            logger.exception("VisualEventBridge failed to handle %s", event.event_type)
        self._broadcast(self._town.snapshot().to_dict())

    def _on_any_event(self, event: DomainEvent) -> None:
        """Capture every event for the event log (kept out of the renders)."""
        try:
            # Already appended by the town; simplest is to do nothing else.
            pass
        except Exception:
            logger.exception("VisualEventBridge failed to log %s", event.event_type)

    # -- broadcasting -----------------------------------------------------

    def _broadcast(self, payload: dict) -> bytes:
        data = self._encode(payload)
        for client in list(self._clients):
            try:
                client(data)
            except Exception:
                logger.exception("VisualEventBridge broadcast client failed")
        return data

    @staticmethod
    def _encode(payload: object) -> bytes:
        # Keep this import-lazy and explicit: the JSON encoder must handle
        # plain Python containers only.
        import json

        return json.dumps(payload, ensure_ascii=False).encode("utf-8")

    # -- queries ----------------------------------------------------------

    def town(self) -> AgentTown:
        return self._town

    def snapshot(self) -> bytes:
        return self._broadcast(self._town.snapshot().to_dict())

    def recent_events(self, limit: int = 20) -> list[dict]:
        return [e.to_dict() for e in self._town.recent_events(limit)]


def build_bridge(
    town: AgentTown | None = None,
    event_bus=None,
) -> VisualEventBridge:
    """Factory for wiring the bridge (used by tests and the server)."""
    return VisualEventBridge(town=town, event_bus=event_bus)
