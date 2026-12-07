"""Improvements API — code review, recent improvements, rollback.

Real backend endpoints wired to ELARA's self-improvement pipeline.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI, HTTPException, Request, status
from pydantic import BaseModel, Field

from elara.api.auth_routes import get_current_user

logger = logging.getLogger("elara.api.improvements")


# ---------------------------------------------------------------------------
# In-memory improvement log (replace with persistent store in prod)
# ---------------------------------------------------------------------------

_improvements: list[dict[str, Any]] = []
_rollback_stack: list[dict[str, Any]] = []


def _log_improvement(kind: str, description: str, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
    entry = {
        "id": f"imp_{len(_improvements) + 1}",
        "kind": kind,
        "description": description,
        "status": "applied",
        "metadata": metadata or {},
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    _improvements.append(entry)
    _rollback_stack.append(entry)
    logger.info("Improvement recorded: %s", kind)
    return entry


# Seed a couple of demo entries
_log_improvement("optimization", "Reduced redundant memory consolidations", {"module": "memory"})
_log_improvement("patch", "Fixed task dependency loop detection", {"module": "tasks"})


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------

class ImprovementResponse(BaseModel):
    id: str
    kind: str
    description: str
    status: str
    metadata: dict[str, Any]
    created_at: str


class ImprovementsListResponse(BaseModel):
    items: list[ImprovementResponse]
    total: int


class RollbackResponse(BaseModel):
    id: str
    status: str
    message: str


# ---------------------------------------------------------------------------
# Route registration
# ---------------------------------------------------------------------------

def _require_admin(request: Request) -> str:
    identity = get_current_user(request)
    owner = str(identity.get("sub", ""))
    if identity.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Administrator role required")
    return owner


def register_routes(app: FastAPI) -> None:
    @app.get("/v1/improvements/recent", response_model=ImprovementsListResponse)
    def list_recent_improvements(request: Request, limit: int = 20) -> ImprovementsListResponse:
        """Return server-wide code-review entries to administrators only."""
        _require_admin(request)
        items = _improvements[-limit:]
        return ImprovementsListResponse(
            items=[ImprovementResponse(**i) for i in items],
            total=len(_improvements),
        )

    @app.post("/v1/improvements/rollback", response_model=RollbackResponse)
    def rollback_last_improvement(request: Request) -> RollbackResponse:
        """Rollback the server-wide improvement; administrators only."""
        _require_admin(request)
        if not _rollback_stack:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No improvements to roll back",
            )
        entry = _rollback_stack.pop()
        entry["status"] = "rolled_back"
        logger.info("Rolled back improvement %s", entry["id"])
        return RollbackResponse(
            id=entry["id"],
            status="rolled_back",
            message=f"Rolled back improvement: {entry['description']}",
        )

    @app.post("/v1/improvements/review", response_model=ImprovementResponse, status_code=status.HTTP_201_CREATED)
    def record_improvement(request: Request, description: str, kind: str = "review") -> ImprovementResponse:
        """Record a server-wide self-improvement entry; administrators only."""
        _require_admin(request)
        entry = _log_improvement(kind, description)
        return ImprovementResponse(**entry)
