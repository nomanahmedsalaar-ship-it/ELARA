"""Morphogenesis engine for ELARA Phase 9 bio-cell organism.

Deterministic reconfiguration decisions based on sustained load thresholds.
No randomness - all decisions are reproducible for testing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any


class ReconfigAction(Enum):
    """Reconfiguration actions the morphogenesis engine can decide."""

    SPAWN_CELL = auto()
    GROW_ORGANELLE = auto()
    SHRINK_ORGANELLE = auto()
    DORMANT_CELL = auto()
    NONE = auto()


@dataclass
class LoadSample:
    """A single load measurement sample."""

    timestamp: float
    workload_profile: dict[str, float]
    total_load: float


@dataclass
class ReconfigDecision:
    """A reconfiguration decision with rationale."""

    action: ReconfigAction
    target: str | None  # e.g., organelle kind or cell id
    reason: str
    timestamp: float


@dataclass
class ConfigHistoryEntry:
    """An entry in the configuration history log."""

    timestamp: float
    before_state: dict[str, Any]
    after_state: dict[str, Any]
    decision: ReconfigDecision


@dataclass
class CellState:
    """State of a single cell in the organism."""

    cell_id: str
    active: bool = True
    organelles: dict[str, int] = field(default_factory=dict)  # kind -> count
    current_load: float = 0.0


@dataclass
class OrganismState:
    """Overall state of the bio-cell organism."""

    cells: dict[str, CellState] = field(default_factory=dict)
    total_energy_capacity: float = 100.0
    config_version: int = 0


class MorphogenesisEngine:
    """Deterministic morphogenesis engine for bio-cell reconfiguration.

    Makes reconfiguration decisions based on sustained load patterns,
    not single spikes. All decisions are reproducible given the same
    input sequence.

    Attributes:
        sustained_window_size: Number of consecutive samples to consider
            for sustained load detection.
        spawn_threshold: Load threshold (0-1) above which to spawn cells.
        shrink_threshold: Load threshold below which to shrink organelles.
        dormant_threshold: Load threshold below which to make cells dormant.
        grow_threshold: Load threshold above which to grow organelles.
    """

    def __init__(
        self,
        sustained_window_size: int = 5,
        spawn_threshold: float = 0.8,
        shrink_threshold: float = 0.3,
        dormant_threshold: float = 0.15,
        grow_threshold: float = 0.6,
    ) -> None:
        """Initialize the morphogenesis engine.

        Args:
            sustained_window_size: Samples needed to confirm sustained load.
            spawn_threshold: Load ratio triggering cell spawn.
            shrink_threshold: Load ratio triggering organelle shrink.
            dormant_threshold: Load ratio triggering cell dormancy.
            grow_threshold: Load ratio triggering organelle growth.
        """
        self.sustained_window_size = sustained_window_size
        self.spawn_threshold = spawn_threshold
        self.shrink_threshold = shrink_threshold
        self.dormant_threshold = dormant_threshold
        self.grow_threshold = grow_threshold

        self._load_history: list[LoadSample] = []
        self._config_history: list[ConfigHistoryEntry] = []
        self._organism_state = OrganismState()
        self._current_time: float = 0.0

    @property
    def config_history(self) -> list[ConfigHistoryEntry]:
        """Return the configuration history log."""
        return list(self._config_history)

    @property
    def organism_state(self) -> OrganismState:
        """Return current organism state."""
        return self._organism_state

    def reset(self) -> None:
        """Reset all state for fresh testing."""
        self._load_history.clear()
        self._config_history.clear()
        self._organism_state = OrganismState()
        self._current_time = 0.0

    def record_load(
        self,
        timestamp: float,
        workload_profile: dict[str, float],
    ) -> None:
        """Record a load sample.

        Args:
            timestamp: Time of the sample.
            workload_profile: Dict of task-kind -> frequency.
        """
        total_load = sum(workload_profile.values())
        sample = LoadSample(
            timestamp=timestamp,
            workload_profile=dict(workload_profile),
            total_load=total_load,
        )
        self._load_history.append(sample)
        self._current_time = timestamp

    def _compute_sustained_load(self) -> float | None:
        """Compute sustained load over the window.

        Returns:
            Average load over the sustained window, or None if
            insufficient samples.
        """
        if len(self._load_history) < self.sustained_window_size:
            return None

        recent = self._load_history[-self.sustained_window_size :]
        # Normalize by max capacity (1.0 = full capacity)
        return sum(s.total_load for s in recent) / len(recent)

    def _get_normalized_load(self) -> float:
        """Get current load normalized to [0, 1] range."""
        if not self._load_history:
            return 0.0
        # Assume max capacity is 1.0 for normalization
        return min(1.0, self._load_history[-1].total_load)

    def decide_reconfiguration(self, timestamp: float) -> ReconfigDecision:
        """Decide on a reconfiguration action based on sustained load.

        Args:
            timestamp: Current time for the decision.

        Returns:
            ReconfigDecision with the chosen action and rationale.
        """
        sustained_load = self._compute_sustained_load()

        if sustained_load is None:
            # Not enough samples for sustained decision
            return ReconfigDecision(
                action=ReconfigAction.NONE,
                target=None,
                reason="Insufficient samples for sustained load analysis",
                timestamp=timestamp,
            )

        # Decision logic - deterministic, threshold-based
        if sustained_load >= self.spawn_threshold:
            # High sustained load: spawn a new cell
            new_cell_id = f"cell_{len(self._organism_state.cells) + 1:03d}"
            return ReconfigDecision(
                action=ReconfigAction.SPAWN_CELL,
                target=new_cell_id,
                reason=f"Sustained load {sustained_load:.2f} >= spawn threshold {self.spawn_threshold}",
                timestamp=timestamp,
            )

        if sustained_load >= self.grow_threshold:
            # Moderate-high load: grow an organelle
            # Find cell with highest load that has capacity to grow
            target = self._select_organelle_growth_target()
            if target:
                return ReconfigDecision(
                    action=ReconfigAction.GROW_ORGANELLE,
                    target=target,
                    reason=f"Sustained load {sustained_load:.2f} >= grow threshold {self.grow_threshold}",
                    timestamp=timestamp,
                )

        if sustained_load <= self.shrink_threshold:
            # Low load: shrink an organelle
            target = self._select_organelle_shrink_target()
            if target:
                return ReconfigDecision(
                    action=ReconfigAction.SHRINK_ORGANELLE,
                    target=target,
                    reason=f"Sustained load {sustained_load:.2f} <= shrink threshold {self.shrink_threshold}",
                    timestamp=timestamp,
                )

        if sustained_load <= self.dormant_threshold:
            # Very low load: make a cell dormant
            target = self._select_dormant_target()
            if target:
                return ReconfigDecision(
                    action=ReconfigAction.DORMANT_CELL,
                    target=target,
                    reason=f"Sustained load {sustained_load:.2f} <= dormant threshold {self.dormant_threshold}",
                    timestamp=timestamp,
                )

        return ReconfigDecision(
            action=ReconfigAction.NONE,
            target=None,
            reason=f"Sustained load {sustained_load:.2f} within normal range",
            timestamp=timestamp,
        )

    def _select_organelle_growth_target(self) -> str | None:
        """Select which organelle to grow. Deterministic selection."""
        if not self._organism_state.cells:
            return None

        # Pick first active cell, deterministic by sorted cell_id
        for cell_id in sorted(self._organism_state.cells.keys()):
            cell = self._organism_state.cells[cell_id]
            if cell.active:
                # Return cell_id:organelle_kind format
                # Default to "processor" if no organelles yet
                if cell.organelles:
                    # Grow the most-loaded organelle kind
                    kind = max(cell.organelles.keys())
                else:
                    kind = "processor"
                return f"{cell_id}:{kind}"

        return None

    def _select_organelle_shrink_target(self) -> str | None:
        """Select which organelle to shrink. Deterministic selection."""
        if not self._organism_state.cells:
            return None

        # Pick first active cell with organelles, deterministic by sorted cell_id
        for cell_id in sorted(self._organism_state.cells.keys()):
            cell = self._organism_state.cells[cell_id]
            if cell.active and cell.organelles:
                # Shrink the least-loaded organelle kind
                kind = min(cell.organelles.keys())
                if cell.organelles[kind] > 0:
                    return f"{cell_id}:{kind}"

        return None

    def _select_dormant_target(self) -> str | None:
        """Select which cell to make dormant. Deterministic selection."""
        if not self._organism_state.cells:
            return None

        # Pick the cell with lowest load, deterministic by sorted cell_id for ties
        active_cells = [
            (cid, c) for cid, c in self._organism_state.cells.items() if c.active
        ]
        if not active_cells:
            return None

        # Sort by load, then by cell_id for determinism
        active_cells.sort(key=lambda x: (x[1].current_load, x[0]))
        return active_cells[0][0]

    def apply_decision(self, decision: ReconfigDecision) -> ConfigHistoryEntry | None:
        """Apply a reconfiguration decision and log it.

        Args:
            decision: The decision to apply.

        Returns:
            ConfigHistoryEntry if applied, None if no-op.
        """
        if decision.action == ReconfigAction.NONE:
            return None

        before_state = self._capture_state()

        if decision.action == ReconfigAction.SPAWN_CELL:
            if decision.target is not None:
                self._organism_state.cells[decision.target] = CellState(
                    cell_id=decision.target
                )

        elif decision.action == ReconfigAction.GROW_ORGANELLE:
            if decision.target and ":" in decision.target:
                cell_id, kind = decision.target.split(":", 1)
                if cell_id in self._organism_state.cells:
                    cell = self._organism_state.cells[cell_id]
                    cell.organelles[kind] = cell.organelles.get(kind, 0) + 1

        elif decision.action == ReconfigAction.SHRINK_ORGANELLE:
            if decision.target and ":" in decision.target:
                cell_id, kind = decision.target.split(":", 1)
                if cell_id in self._organism_state.cells:
                    cell = self._organism_state.cells[cell_id]
                    if kind in cell.organelles and cell.organelles[kind] > 0:
                        cell.organelles[kind] -= 1

        elif decision.action == ReconfigAction.DORMANT_CELL:
            if decision.target in self._organism_state.cells:
                self._organism_state.cells[decision.target].active = False

        self._organism_state.config_version += 1
        after_state = self._capture_state()

        entry = ConfigHistoryEntry(
            timestamp=decision.timestamp,
            before_state=before_state,
            after_state=after_state,
            decision=decision,
        )
        self._config_history.append(entry)
        return entry

    def _capture_state(self) -> dict[str, Any]:
        """Capture current state for history logging."""
        return {
            "config_version": self._organism_state.config_version,
            "cell_count": len(self._organism_state.cells),
            "active_cells": sum(1 for c in self._organism_state.cells.values() if c.active),
            "cells": {
                cid: {
                    "active": c.active,
                    "organelles": dict(c.organelles),
                    "current_load": c.current_load,
                }
                for cid, c in self._organism_state.cells.items()
            },
        }

    def update_cell_load(self, cell_id: str, load: float) -> None:
        """Update the current load for a specific cell.

        Args:
            cell_id: The cell identifier.
            load: The new load value.
        """
        if cell_id in self._organism_state.cells:
            self._organism_state.cells[cell_id].current_load = load

    def get_load_trend(self) -> str:
        """Get the load trend direction based on recent samples.

        Returns:
            'increasing', 'decreasing', or 'stable'.
        """
        if len(self._load_history) < 2:
            return "stable"

        recent = self._load_history[-self.sustained_window_size :]
        if len(recent) < 2:
            return "stable"

        first_half = sum(s.total_load for s in recent[: len(recent) // 2])
        second_half = sum(s.total_load for s in recent[len(recent) // 2 :])

        if second_half > first_half * 1.1:
            return "increasing"
        elif second_half < first_half * 0.9:
            return "decreasing"
        return "stable"
