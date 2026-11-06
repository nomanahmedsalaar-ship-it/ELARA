"""Agent API — REST endpoints for agent position tracking and movement."""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel, Field

from elara.agents.registry import AgentRegistry
from elara.events import AgentMoved, get_event_bus

logger = logging.getLogger("elara.api.agents")

# ---------------------------------------------------------------------------
# Global agent store + EventBus
# ---------------------------------------------------------------------------

_agent_registry: AgentRegistry | None = None
_event_bus = get_event_bus()


def _get_registry() -> AgentRegistry:
    global _agent_registry
    if _agent_registry is None:
        _agent_registry = AgentRegistry()
    return _agent_registry


def _emit_agent_moved(agent_id: str, x: float, y: float) -> None:
    """Publish the real event behind a position change (3D sync)."""
    _event_bus.publish(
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

def register_routes(app: FastAPI) -> None:
    @app.get("/v1/agents/positions", response_model=PositionsResponse)
    def list_agent_positions() -> PositionsResponse:
        """Return current positions and statuses of all tracked agents."""
        reg = _get_registry()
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
    def move_agent(request: AgentMoveRequest) -> MoveResponse:
        """Update an agent's position on the 2D map."""
        reg = _get_registry()
        agents = getattr(reg, "_agents", {})
        if request.agent_id not in agents:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Agent not found",
            )
        agents[request.agent_id]["x"] = request.x
        agents[request.agent_id]["y"] = request.y
        agents[request.agent_id]["last_seen"] = time.time()
        agents[request.agent_id]["status"] = "moving"
        logger.debug("Moved agent %s to (%.2f, %.2f)", request.agent_id, request.x, request.y)
        return MoveResponse(
            agent_id=request.agent_id,
            x=request.x,
            y=request.y,
            status="moving",
        )
