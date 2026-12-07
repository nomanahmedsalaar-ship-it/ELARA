"""Cell API — REST endpoints for bio-cell colony management."""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request, status

from elara.api.auth_routes import get_current_user
from pydantic import BaseModel, Field

from elara.bio.cell import BioCell, CellKind, CellRegistry, CellState
from elara.bio.integration import CellOrchestrator

logger = logging.getLogger("elara.api.cells")


# ---------------------------------------------------------------------------
# Pydantic Models
# ---------------------------------------------------------------------------


class CellResponse(BaseModel):
    id: str
    name: str
    kind: str
    state: str
    health: float
    organelles: list[dict[str, Any]]
    capabilities: list[str]
    metadata: dict[str, Any]
    created_at: str | None = None


class CellsListResponse(BaseModel):
    cells: list[CellResponse]
    total: int


class CellActionResponse(BaseModel):
    id: str
    name: str
    previous_state: str
    current_state: str
    message: str


# ---------------------------------------------------------------------------
# Global colony store (initialized at server startup)
# ---------------------------------------------------------------------------

# Real cell registry populated with actual BioCell instances
_colony_registry: CellRegistry | None = None
_colony_orchestrator: CellOrchestrator | None = None
_account_colonies: dict[str, tuple[CellRegistry, CellOrchestrator]] = {}
_account_colonies_lock = threading.RLock()


def get_colony(owner_id: str | None = None) -> tuple[CellRegistry, CellOrchestrator]:
    """Return a cell colony; authenticated API callers receive an isolated colony."""
    global _colony_registry, _colony_orchestrator
    if owner_id is not None:
        owner = str(owner_id).strip().lower()
        if not owner:
            raise ValueError("Authenticated account ID is required")
        with _account_colonies_lock:
            colony = _account_colonies.get(owner)
            if colony is None:
                registry = CellRegistry()
                orchestrator = CellOrchestrator(registry=registry)
                _seed_default_colony(registry)
                colony = (registry, orchestrator)
                _account_colonies[owner] = colony
            return colony
    if _colony_registry is None:
        _colony_registry = CellRegistry()
        _colony_orchestrator = CellOrchestrator(registry=_colony_registry)
        _seed_default_colony(_colony_registry)
    assert _colony_registry is not None and _colony_orchestrator is not None
    return _colony_registry, _colony_orchestrator


def _account_colony(request: Request) -> tuple[CellRegistry, CellOrchestrator]:
    identity = get_current_user(request)
    return get_colony(str(identity["sub"]))


def _seed_default_colony(registry: CellRegistry) -> None:
    """Populate the registry with one representative cell per CellKind."""
    import uuid

    kind_roles = {
        CellKind.NUCLEUS: "nucleus",
        CellKind.CYTOPLASM: "cytoplasm",
        CellKind.SENTINEL: "sentinel",
        CellKind.EXECUTOR: "executor",
        CellKind.HIPPOCAMPUS: "hippocampus",
        CellKind.CORTEX: "cortex",
        CellKind.SENSORY: "sensory",
        CellKind.SCOUT: "scout",
        CellKind.ARTISAN: "artisan",
        CellKind.QUALITY: "quality",
        CellKind.LIMB: "limb",
        CellKind.CREATOR: "creator",
        CellKind.GENERIC: "generic",
    }

    for kind, role in kind_roles.items():
        cid = f"cell_{role}_{uuid.uuid4().hex[:6]}"
        cell = BioCell(id=cid, name=f"{kind.value} cell", kind=kind.value)
        # Activate so it shows as running in the dashboard
        cell.activate()
        registry.register(cell)
        logger.info("Seeded cell %s (%s)", cid, kind.value)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _cell_to_response(cell: BioCell) -> CellResponse:
    from elara.bio.integration import CellOrchestrator
    from elara.bio.cell import CellKind

    try:
        kind_enum = CellKind(cell.kind)
        capabilities = list(CellOrchestrator._registry.__class__.get_cell_capabilities.__func__  # type: ignore[attr-defined]
                           ) if hasattr(CellOrchestrator, "_registry") else []
        # Simpler: use the registry helper directly
        from elara.bio.cell import get_capabilities_for_cell_kind
        capabilities = sorted(get_capabilities_for_cell_kind(kind_enum))
    except Exception:
        capabilities = []

    return CellResponse(
        id=cell.id,
        name=cell.name or cell.id,
        kind=cell.kind,
        state=cell.state.value,
        health=cell.health(),
        organelles=[
            {
                "id": o.id,
                "name": o.name,
                "kind": o.kind,
                "utilization": round(o.utilization(), 2),
            }
            for o in cell.list_organelles()
        ],
        capabilities=capabilities,
        metadata=cell.metadata or {},
        created_at=datetime.now(timezone.utc).isoformat(),
    )


# ---------------------------------------------------------------------------
# Route Registration
# ---------------------------------------------------------------------------


def register_routes(app: FastAPI) -> None:
    """Register cell management routes."""

    @app.get("/v1/cells", response_model=CellsListResponse)
    def list_cells(
        request: Request,
        kind: str | None = Query(default=None),
        state: str | None = Query(default=None),
    ) -> CellsListResponse:
        """List only the authenticated account's bio-cells."""
        registry, _ = _account_colony(request)
        cells = registry.list_all()

        if kind:
            cells = [c for c in cells if c.kind == kind]
        if state:
            try:
                target = CellState(state)
                cells = [c for c in cells if c.state is target]
            except ValueError:
                raise HTTPException(status_code=400, detail=f"Invalid state: {state}")

        return CellsListResponse(
            cells=[_cell_to_response(c) for c in cells],
            total=len(cells),
        )

    @app.get("/v1/cells/{cell_id}", response_model=CellResponse)
    def get_cell(cell_id: str, request: Request) -> CellResponse:
        """Get details of a cell belonging to the authenticated account."""
        registry, _ = _account_colony(request)
        cell = registry.get(cell_id)
        if cell is None:
            raise HTTPException(status_code=404, detail="Cell not found")
        return _cell_to_response(cell)

    @app.post(
        "/v1/cells/{cell_id}/start",
        response_model=CellActionResponse,
        status_code=status.HTTP_200_OK,
    )
    def start_cell(cell_id: str, request: Request) -> CellActionResponse:
        """Activate a cell belonging to the authenticated account."""
        registry, _ = _account_colony(request)
        cell = registry.get(cell_id)
        if cell is None:
            raise HTTPException(status_code=404, detail="Cell not found")
        prev = cell.state.value
        try:
            cell.activate()
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return CellActionResponse(
            id=cell.id,
            name=cell.name or cell.id,
            previous_state=prev,
            current_state=cell.state.value,
            message=f"Cell {cell_id} activated",
        )

    @app.post(
        "/v1/cells/{cell_id}/stop",
        response_model=CellActionResponse,
        status_code=status.HTTP_200_OK,
    )
    def stop_cell(cell_id: str, request: Request) -> CellActionResponse:
        """Quarantine a cell belonging to the authenticated account."""
        registry, _ = _account_colony(request)
        cell = registry.get(cell_id)
        if cell is None:
            raise HTTPException(status_code=404, detail="Cell not found")
        prev = cell.state.value
        try:
            cell.quarantine()
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return CellActionResponse(
            id=cell.id,
            name=cell.name or cell.id,
            previous_state=prev,
            current_state=cell.state.value,
            message=f"Cell {cell_id} quarantined",
        )

    @app.post(
        "/v1/cells/{cell_id}/restart",
        response_model=CellActionResponse,
        status_code=status.HTTP_200_OK,
    )
    def restart_cell(cell_id: str, request: Request) -> CellActionResponse:
        """Restart a cell belonging to the authenticated account."""
        registry, _ = _account_colony(request)
        cell = registry.get(cell_id)
        if cell is None:
            raise HTTPException(status_code=404, detail="Cell not found")
        prev = cell.state.value
        try:
            # If not already DECEASED, transition to DECEASED first
            if cell.state is not CellState.DECEASED:
                if cell.state is CellState.DORMANT:
                    cell.demise()
                elif cell.state is CellState.QUARANTINED:
                    cell.demise()
                elif cell.state is CellState.ACTIVE:
                    cell.demise()
                elif cell.state is CellState.BIRTH:
                    # Already at BIRTH, just activate
                    cell.activate()
                    return CellActionResponse(
                        id=cell.id,
                        name=cell.name or cell.id,
                        previous_state=prev,
                        current_state=cell.state.value,
                        message=f"Cell {cell_id} activated",
                    )
            # Now DECEASED → birth → activate
            if cell.state is CellState.DECEASED:
                cell.birth()
                cell.activate()
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return CellActionResponse(
            id=cell.id,
            name=cell.name or cell.id,
            previous_state=prev,
            current_state=cell.state.value,
            message=f"Cell {cell_id} restarted",
        )
