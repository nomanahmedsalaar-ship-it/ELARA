from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from elara.bio.organelle import Organelle


class CellKind(str, Enum):
    """Named cell types in the ELARA colony."""
    NUCLEUS = "nucleus"        # Core identity + registry
    CYTOPLASM = "cytoplasm"    # Morphogenesis + energy
    SENTINEL = "sentinel"      # Immune + communication
    EXECUTOR = "executor"      # Task execution
    HIPPOCAMPUS = "hippocampus" # Memory management
    CORTEX = "cortex"          # Master orchestration
    SENSORY = "sensory"        # Voice/perception
    SCOUT = "scout"            # Browser/research
    ARTISAN = "artisan"        # Coding
    QUALITY = "quality"        # Verification
    LIMB = "limb"              # Device management
    GENERIC = "generic"


class CellState(str, Enum):
    BIRTH = "birth"
    ACTIVE = "active"
    DORMANT = "dormant"
    QUARANTINED = "quarantined"
    DECEASED = "deceased"


# Allowable transitions: from_state -> set of valid next states
_VALID_TRANSITIONS: dict[str, set[str]] = {
    CellState.BIRTH: {CellState.ACTIVE, CellState.DECEASED},
    CellState.ACTIVE: {CellState.DORMANT, CellState.QUARANTINED, CellState.DECEASED},
    CellState.DORMANT: {CellState.ACTIVE, CellState.DECEASED},
    CellState.QUARANTINED: {CellState.ACTIVE, CellState.DECEASED},
    CellState.DECEASED: set(),
}


@dataclass
class BioCell:
    """A living cell composed of organelles."""

    id: str
    name: str = ""
    kind: str = "generic"
    _state: CellState = field(default=CellState.BIRTH, init=False)
    _organelles: dict[str, Organelle] = field(default_factory=dict, init=False)
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def state(self) -> CellState:
        return self._state

    # ------------------------------------------------------------------ lifecycle
    def activate(self) -> None:
        self._transition(CellState.ACTIVE)

    def dormancy(self) -> None:
        self._transition(CellState.DORMANT)

    def quarantine(self) -> None:
        self._transition(CellState.QUARANTINED)

    def demise(self) -> None:
        self._transition(CellState.DECEASED)

    def _transition(self, next_state: CellState) -> None:
        valid = _VALID_TRANSITIONS.get(self._state, set())
        if next_state not in valid:
            raise ValueError(
                f"Cannot transition from {self._state.value} to {next_state.value}"
            )
        self._state = next_state

    # ------------------------------------------------------------------ organelles
    def add_organelle(self, organelle: Organelle) -> None:
        if self._state is CellState.DECEASED:
            raise RuntimeError("Cannot add organelles to a deceased cell")
        self._organelles[organelle.id] = organelle

    def remove_organelle(self, organelle_id: str) -> Organelle | None:
        if self._state is CellState.DECEASED:
            raise RuntimeError("Cannot remove organelles from a deceased cell")
        return self._organelles.pop(organelle_id, None)

    def list_organelles(self) -> list[Organelle]:
        return list(self._organelles.values())

    def find_organelle(self, kind: str) -> list[Organelle]:
        return [o for o in self._organelles.values() if o.kind == kind]

    # ------------------------------------------------------------------ processing
    def process_message(self, payload: dict[str, Any], organelle_kind: str | None = None) -> list[dict[str, Any]]:
        """Route a message to matching organelles and return results."""
        if self._state is CellState.DECEASED:
            raise RuntimeError("Cannot process messages on a deceased cell")
        targets: list[Organelle]
        if organelle_kind:
            targets = [o for o in self._organelles.values() if o.kind == organelle_kind]
        else:
            targets = list(self._organelles.values())
        return [o.process(payload) for o in targets]

    # ------------------------------------------------------------------ health
    def health(self) -> float:
        """Score 0–100 based on organelle utilization and state."""
        if self._state is CellState.DECEASED:
            return 0.0
        if self._state is CellState.BIRTH:
            return 100.0
        if not self._organelles:
            return 50.0
        total_util = sum(o.utilization() for o in self._organelles.values())
        avg_util = total_util / len(self._organelles)
        score = max(0.0, (1 - avg_util) * 100)
        if self._state is CellState.QUARANTINED:
            score *= 0.5
        if self._state is CellState.DORMANT:
            score = max(score, 25.0)
        return round(score, 1)

    # ------------------------------------------------------------------ convenience
    def birth(self) -> "BioCell":
        """Re-create a fresh cell from the same id (idempotent when already BIRTH)."""
        if self._state not in (CellState.BIRTH, CellState.DECEASED):
            raise ValueError("Can only birth from BIRTH or DECEASED state")
        if self._state is CellState.DECEASED:
            self._state = CellState.BIRTH
            self._organelles.clear()
        return self


class CellRegistry:
    """Central registry of BioCells."""

    def __init__(self) -> None:
        self._cells: dict[str, BioCell] = {}

    def register(self, cell: BioCell) -> None:
        self._cells[cell.id] = cell

    def deregister(self, cell_id: str) -> BioCell | None:
        return self._cells.pop(cell_id, None)

    def get(self, cell_id: str) -> BioCell | None:
        return self._cells.get(cell_id)

    def list_active(self) -> list[BioCell]:
        return [c for c in self._cells.values() if c.state is CellState.ACTIVE]

    def list_all(self) -> list[BioCell]:
        return list(self._cells.values())

    def find_by_kind(self, kind: str) -> list[BioCell]:
        return [c for c in self._cells.values() if c.kind == kind]

    def find_by_state(self, state: CellState) -> list[BioCell]:
        return [c for c in self._cells.values() if c.state is state]
