from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Organelle:
    """Base organelle inside a BioCell."""

    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    name: str = ""
    kind: str = "generic"
    capacity: float = 1.0
    workload: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)

    def utilization(self) -> float:
        """Return current workload / capacity (0–1, capped)."""
        if self.capacity <= 0:
            return 1.0 if self.workload > 0 else 0.0
        return min(self.workload / self.capacity, 1.0)

    def process(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Handle a message; override in subclasses."""
        self.workload = max(0.0, self.workload - 0.1)
        return {"status": "handled", "organelle": self.name}

    def _adjust_workload(self, delta: float) -> None:
        self.workload = max(0.0, self.workload + delta)


@dataclass
class MemoryOrganelle(Organelle):
    """Stores and retrieves data."""

    kind: str = "memory"
    store: dict[str, Any] = field(default_factory=dict)

    def process(self, payload: dict[str, Any]) -> dict[str, Any]:
        action = payload.get("action", "read")
        key = payload.get("key")
        value = payload.get("value")
        cost = 0.1

        if action == "write" and key is not None:
            self.store[key] = value
            self._adjust_workload(cost)
            return {"status": "stored", "key": key}
        if action == "read" and key is not None:
            self._adjust_workload(cost)
            return {"status": "read", "key": key, "value": self.store.get(key)}
        if action == "delete" and key is not None:
            self.store.pop(key, None)
            self._adjust_workload(cost)
            return {"status": "deleted", "key": key}
        self._adjust_workload(cost)
        return {"status": "unknown_action", "action": action}


@dataclass
class ProcessingOrganelle(Organelle):
    """Computational workloads."""

    kind: str = "processing"

    def process(self, payload: dict[str, Any]) -> dict[str, Any]:
        duration = payload.get("duration", 1)
        cost = min(float(duration) * 0.2, self.capacity)
        if cost > 0:
            self._adjust_workload(cost)
        result = payload.get("expression")
        return {"status": "computed", "cost": cost, "result": result}


@dataclass
class CommunicationOrganelle(Organelle):
    """Inter-cell messaging."""

    kind: str = "communication"
    outgoing: list[dict[str, Any]] = field(default_factory=list)

    def process(self, payload: dict[str, Any]) -> dict[str, Any]:
        direction = payload.get("direction", "out")
        if direction == "out":
            msg = payload.get("message", {})
            self.outgoing.append(msg)
            self._adjust_workload(0.15)
            return {"status": "queued_out", "message": msg}
        if direction == "in":
            self._adjust_workload(0.1)
            return {"status": "received", "message": payload.get("message")}
        self._adjust_workload(0.05)
        return {"status": "no_op"}


@dataclass
class ImmuneOrganelle(Organelle):
    """Threat detection and response."""

    kind: str = "immune"
    threat_log: list[dict[str, Any]] = field(default_factory=list)

    def process(self, payload: dict[str, Any]) -> dict[str, Any]:
        action = payload.get("action", "scan")
        if action == "scan":
            self._adjust_workload(0.2)
            return {"status": "scan_complete", "threats": len(self.threat_log)}
        if action == "flag":
            threat = payload.get("threat", {})
            self.threat_log.append(threat)
            self._adjust_workload(0.3)
            return {"status": "threat_flagged", "threat": threat}
        if action == "clear":
            self.threat_log.clear()
            return {"status": "log_cleared"}
        self._adjust_workload(0.1)
        return {"status": "unknown_action", "action": action}
