"""Agent API — REST endpoints for agent position tracking and movement."""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any
import threading

from fastapi import FastAPI, HTTPException, Request, status
from pydantic import BaseModel, Field

from elara.agents.registry import AgentRegistry
from elara.api.auth_routes import get_current_user
from elara.events import AgentMoved, get_event_bus

logger = logging.getLogger("elara.api.agents")

# ---------------------------------------------------------------------------
# Per-account agent registries + shared event bus
# ---------------------------------------------------------------------------

_agent_registries: dict[str, AgentRegistry] = {}
_agent_registry_lock = threading.RLock()
_event_bus = get_event_bus()  # legacy/system compatibility only
_event_bus_registry = None


def _get_registry(owner_id: str) -> AgentRegistry:
    """Return a registry isolated to one authenticated account."""
    owner = str(owner_id or "").strip()
    if not owner:
        raise ValueError("Authenticated account ID is required")
    with _agent_registry_lock:
        registry = _agent_registries.get(owner)
        if registry is None:
            registry = AgentRegistry()
            _agent_registries[owner] = registry
        return registry


def _emit_agent_moved(owner_id: str, agent_id: str, x: float, y: float) -> None:
    """Publish position changes only to the authenticated owner's event stream."""
    if _event_bus_registry is None:
        raise RuntimeError("Account EventBus registry is not initialized")
    _event_bus_registry.for_owner(owner_id).publish(
        AgentMoved(
            source="agent_routes",
            message=f"moved {agent_id} to ({x:.2f}, {y:.2f})",
            agent_name=agent_id,
            x=round(x, 3),
            y=round(y, 3),
        )
    )


# Seed some demo agents if empty
def _seed_agents(reg: AgentRegistry) -> None:
    import random
    names = ["Scout-1", "Scout-2", "Executor-1", "Sensory-1", "Artisan-1"]
    kinds = ["scout", "scout", "executor", "sensory", "artisan"]
    for i, (name, kind) in enumerate(zip(names, kinds)):
        agent_id = f"agent_{i}_{int(time.time())}"
        # Create a simple dict-based agent stub since Agent class
        # may not expose position. We store positions separately.
        reg._agents[agent_id] = {  # type: ignore[attr-defined]
            "id": agent_id,
            "name": name,
            "kind": kind,
            "x": random.uniform(0, 100),
            "y": random.uniform(0, 100),
            "status": "idle",
            "last_seen": time.time(),
        }


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------

class AgentPositionResponse(BaseModel):
    id: str
    name: str
    kind: str
    x: float
    y: float
    status: str
    last_seen: str


class PositionsResponse(BaseModel):
    agents: list[AgentPositionResponse]
    updated_at: str


class AgentMoveRequest(BaseModel):
    agent_id: str = Field(min_length=1)
    x: float
    y: float


class MoveResponse(BaseModel):
    agent_id: str
    x: float
    y: float
    status: str


# ---------------------------------------------------------------------------
# Route registration
# ---------------------------------------------------------------------------

def register_routes(app: FastAPI, event_bus_registry: Any = None) -> None:
    """Register account-scoped agent routes and event publication."""
    global _event_bus_registry
    _event_bus_registry = event_bus_registry

    @app.get("/v1/agents/positions", response_model=PositionsResponse)
    def list_agent_positions(request: Request) -> PositionsResponse:
        """Return positions belonging only to the authenticated account."""
        identity = get_current_user(request)
        reg = _get_registry(str(identity["sub"]))
        # Ensure the registry has an agents dict (AgentRegistry may differ)
        agents_data = []
        if hasattr(reg, "_agents"):
            raw = reg._agents  # type: ignore[attr-defined]
            if not raw:
                _seed_agents(reg)
                raw = reg._agents  # type: ignore[attr-defined]
            for aid, a in raw.items():
                agents_data.append(AgentPositionResponse(
                    id=a.get("id", aid),
                    name=a.get("name", aid),
                    kind=a.get("kind", "generic"),
                    x=float(a.get("x", 0.0)),
                    y=float(a.get("y", 0.0)),
                    status=a.get("status", "idle"),
                    last_seen=datetime.fromtimestamp(
                        a.get("last_seen", time.time()), tz=timezone.utc
                    ).isoformat(),
                ))
        else:
            _seed_agents(reg)
            if hasattr(reg, "_agents"):
                raw = reg._agents  # type: ignore[attr-defined]
                for aid, a in raw.items():
                    agents_data.append(AgentPositionResponse(
                        id=a.get("id", aid),
                        name=a.get("name", aid),
                        kind=a.get("kind", "generic"),
                        x=float(a.get("x", 0.0)),
                        y=float(a.get("y", 0.0)),
                        status=a.get("status", "idle"),
                        last_seen=datetime.fromtimestamp(
                            a.get("last_seen", time.time()), tz=timezone.utc
                        ).isoformat(),
                    ))
        return PositionsResponse(
            agents=agents_data,
            updated_at=datetime.now(timezone.utc).isoformat(),
        )

    @app.post("/v1/agents/move", response_model=MoveResponse)
    def move_agent(body: AgentMoveRequest, request: Request) -> MoveResponse:
        """Update an agent position inside the authenticated account only."""
        identity = get_current_user(request)
        reg = _get_registry(str(identity["sub"]))
        agents = getattr(reg, "_agents", {})
        if body.agent_id not in agents:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Agent not found",
            )
        agents[body.agent_id]["x"] = body.x
        agents[body.agent_id]["y"] = body.y
        agents[body.agent_id]["last_seen"] = time.time()
        agents[body.agent_id]["status"] = "moving"
        _emit_agent_moved(str(identity["sub"]), body.agent_id, body.x, body.y)
        logger.debug("Moved agent %s to (%.2f, %.2f)", body.agent_id, body.x, body.y)
        return MoveResponse(
            agent_id=body.agent_id,
            x=body.x,
            y=body.y,
            status="moving",
        )
