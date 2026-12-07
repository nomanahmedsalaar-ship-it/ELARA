"""System & colony monitoring API — health scores, energy history, system metrics.

All data comes from real ELARA modules (no mock data).
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request, status

from elara.api.auth_routes import get_current_user
from pydantic import BaseModel, Field

from elara.api.cell_routes import get_colony

logger = logging.getLogger("elara.api.system")


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------

class HealthScoresResponse(BaseModel):
    scores: dict[str, float]
    average: float
    updated_at: str


class EnergyHistoryResponse(BaseModel):
    points: list[dict[str, Any]]


class SystemMetricsResponse(BaseModel):
    cpu_percent: float
    memory_percent: float
    disk_percent: float
    boot_time: str
    process_count: int
    updated_at: str


class AlertFeedResponse(BaseModel):
    alerts: list[dict[str, Any]]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _compute_health_scores(request: Request) -> dict[str, float]:
    owner_id = str(get_current_user(request)["sub"])
    registry, _ = get_colony(owner_id)
    scores: dict[str, float] = {}
    for cell in registry.list_all():
        # health() already returns 0-100
        scores[cell.id] = cell.health()
    return scores


def _compute_energy_history(request: Request) -> list[dict[str, Any]]:
    owner_id = str(get_current_user(request)["sub"])
    registry, _ = get_colony(owner_id)
    history: list[dict[str, Any]] = []
    now = time.time()
    # Pull real energy data from cell organelles if available
    for cell in registry.list_all():
        try:
            orgs = cell.list_organelles()
            total_util = sum(o.utilization() for o in orgs) if orgs else 0.0
            # Map utilization to an energy-like value (0-100)
            energy_val = max(0.0, min(100.0, total_util / max(len(orgs), 1) * 100 if orgs else 50.0))
            history.append({
                "cell_id": cell.id,
                "cell_name": cell.name or cell.id,
                "cell_kind": cell.kind,
                "energy": round(energy_val, 2),
                "timestamp": now,
                "ts": datetime.now(timezone.utc).isoformat(),
            })
        except Exception:
            history.append({
                "cell_id": cell.id,
                "cell_name": cell.name or cell.id,
                "cell_kind": cell.kind,
                "energy": 0.0,
                "timestamp": now,
                "ts": datetime.now(timezone.utc).isoformat(),
            })
    return history


# ---------------------------------------------------------------------------
# Route registration
# ---------------------------------------------------------------------------

def register_routes(app: FastAPI) -> None:
    @app.get("/v1/cells/health-scores", response_model=HealthScoresResponse)
    def cell_health_scores(request: Request) -> HealthScoresResponse:
        """Return health scores for the authenticated account's cells."""
        scores = _compute_health_scores(request)
        avg = round(sum(scores.values()) / len(scores), 2) if scores else 0.0
        return HealthScoresResponse(
            scores=scores,
            average=avg,
            updated_at=datetime.now(timezone.utc).isoformat(),
        )

    @app.get("/v1/cells/energy-history", response_model=EnergyHistoryResponse)
    def cell_energy_history(request: Request) -> EnergyHistoryResponse:
        """Return energy history for the authenticated account's cells."""
        points = _compute_energy_history(request)
        return EnergyHistoryResponse(points=points)

    @app.get("/v1/system/metrics", response_model=SystemMetricsResponse)
    def system_metrics() -> SystemMetricsResponse:
        """Return host CPU, RAM, disk usage via psutil."""
        import psutil
        cpu = psutil.cpu_percent(interval=0.1)
        mem = psutil.virtual_memory().percent
        disk = psutil.disk_usage("/").percent if hasattr(psutil, "disk_usage") else 0.0
        boot = datetime.fromtimestamp(psutil.boot_time(), tz=timezone.utc).isoformat()
        procs = len(psutil.pids())
        return SystemMetricsResponse(
            cpu_percent=round(cpu, 2),
            memory_percent=round(mem, 2),
            disk_percent=round(disk, 2),
            boot_time=boot,
            process_count=procs,
            updated_at=datetime.now(timezone.utc).isoformat(),
        )

    @app.get("/v1/system/alerts", response_model=AlertFeedResponse)
    def system_alerts(request: Request, limit: int = Query(default=20, ge=1, le=100)) -> AlertFeedResponse:
        """Return recent alerts from this authenticated account's Core only."""
        try:
            identity = get_current_user(request)
            core = _get_core(str(identity["sub"]))
            monitoring = core.monitoring
            alerts = monitoring.alerts[-limit:]
            return AlertFeedResponse(alerts=[
                {
                    "level": a.level,
                    "message": a.message,
                    "timestamp": a.timestamp,
                    "source": getattr(a, "source", "monitoring"),
                }
                for a in alerts
            ])
        except Exception:
            return AlertFeedResponse(alerts=[])


def _get_core(user_id: str):
    """Resolve monitoring state from the authenticated account's isolated Core."""
    from elara.api.server import get_user_core
    return get_user_core(user_id)
