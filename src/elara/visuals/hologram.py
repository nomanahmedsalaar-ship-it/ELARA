"""Owner hologram arrival sequence (Phase 3).

The hologram is a slow, deliberate choreography for the owner's presence: the
commander figure materialises out of a fading particle field, rises and
"forms", settles into an idle float, and can be dismissed deliberately.

Guiding constraint: the holographic commander represents an owner presence
that is triggered by a real system event (the runtime starting / the owner
signalling in). It does not play factory-made animation loops; its state
machine only advances when an arrival or dismissal request is committed, and
its timeline is driven by wall-clock deltas.

State machine:
    ABSENT -> ARRIVING -> PRESENT -> DEPARTING -> ABSENT
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Any

__all__ = [
    "HologramState",
    "HologramPhase",
    "HologramSequence",
    "HologramChoreography",
]


class HologramState(str, Enum):
    ABSENT = "absent"
    ARRIVING = "arriving"
    PRESENT = "present"
    DEPARTING = "departing"


class HologramPhase(str, Enum):
    FADE_IN_PARTICLES = "fade_in_particles"
    RAISE = "raise"
    FORM = "form"
    IDLE = "idle"
    DEPART = "depart"


@dataclass(frozen=True)
class HologramTiming:
    """Seconds from sequence start to each phase boundary."""

    fade_in_particles: float = 0.8
    rise: float = 0.6
    form: float = 0.8
    idle: float = 3.0
    depart: float = 1.4

    def boundaries(self) -> dict[HologramPhase, float]:
        return {
            HologramPhase.FADE_IN_PARTICLES: self.fade_in_particles,
            HologramPhase.RAISE: self.fade_in_particles + self.rise,
            HologramPhase.FORM: self.fade_in_particles + self.rise + self.form,
            HologramPhase.IDLE: self.fade_in_particles + self.rise + self.form + self.idle,
        }


@dataclass(frozen=True)
class HologramSnapshot:
    """Single frame of the hologram sequence, served over the visual bus."""

    state: HologramState
    phase: HologramPhase
    elapsed: float
    progress: float  # 0..1 within current phase
    ambient: float  # 0..1 overall glow intensity

    def to_dict(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "phase": self.phase,
            "elapsed": round(self.elapsed, 3),
            "progress": round(self.progress, 3),
            "ambient": round(self.ambient, 3),
        }


class HologramSequence:
    """Owns the hologram master state + timeline.

    The sequence is DETERMINISTIC: phases advance only by an externally
    supplied ``tick(dt)`` and driven requests (``arrive``/``dismiss``).
    Nothing here fabricates a presence: ``ABSENT`` is the default until an
    arrival is requested, and the arrival itself originates from a real
    event published by the runtime (owner signals in), not by this class.
    """

    def __init__(self, timings: HologramTiming | None = None) -> None:
        self.timings = timings or HologramTiming()
        self._state = HologramState.ABSENT
        self._phase = HologramPhase.FADE_IN_PARTICLES
        self._elapsed = 0.0
        self._progress = 0.0
        self._last_tick = datetime.now(timezone.utc).timestamp()

    # -- public API -------------------------------------------------------

    @property
    def state(self) -> HologramState:
        return self._state

    @property
    def phase(self) -> HologramPhase:
        return self._phase

    @property
    def elapsed(self) -> float:
        return self._elapsed

    def tick(self, dt: float) -> None:
        """Advance the sequence by ``dt`` seconds (real elapsed time)."""
        if self._state is HologramState.ABSENT:
            return
        self._last_tick = datetime.now(timezone.utc).timestamp()
        self._elapsed += max(0.0, dt)
        boundaries = self.timings.boundaries()
        progress = self._progress

        if self._state is HologramState.ARRIVING:
            progress = min(1.0, self._elapsed / boundaries[HologramPhase.FORM])
            if self._elapsed >= boundaries[HologramPhase.FORM]:
                self._state = HologramState.PRESENT
                self._phase = HologramPhase.IDLE
                progress = 1.0
        elif self._state is HologramState.DEPARTING:
            progress = min(1.0, self._elapsed / self.timings.depart)
            if self._elapsed >= self.timings.depart:
                self._state = HologramState.ABSENT
                self._phase = HologramPhase.FADE_IN_PARTICLES
        self._progress = progress

    def arrive(self) -> None:
        """Commit an owner presence arrival (triggered by the owner's real
        system signal). Idempotent: an ongoing sequence is first allowed to
        finish before re-arming."""
        if self._state in (HologramState.ARRIVING, HologramState.PRESENT):
            if self._state is HologramState.PRESENT:
                self._state = HologramState.DEPARTING
            return
        self._state = HologramState.ARRIVING
        self._phase = HologramPhase.FADE_IN_PARTICLES
        self._elapsed = 0.0
        self._progress = 0.0

    def dismiss(self) -> None:
        """Request a deliberate departure. Safe in any state."""
        if self._state is HologramState.ABSENT:
            return
        self._state = HologramState.DEPARTING
        self._phase = HologramPhase.DEPART
        self._elapsed = 0.0
        self._progress = 0.0

    def snapshot(self) -> HologramSnapshot:
        ambient = 0.0
        if self._state is HologramState.PRESENT:
            ambient = 0.9
        elif self._state in (HologramState.ARRIVING, HologramState.DEPARTING):
            ambient = 0.3 + 0.7 * self._progress
        return HologramSnapshot(
            state=self._state,
            phase=self._phase,
            elapsed=round(self._elapsed, 3),
            progress=round(self._progress, 3),
            ambient=round(ambient, 3),
        )


class HologramChoreography:
    """Frontend-facing choreography descriptor (timings + visual knobs).

    The Python side owns the timeline and triggers; the browser renders the
    choreography. Keeping both sides small and versioned independently of
    each other is what lets the visuals grow without rewriting the
    foundation.
    """

    def __init__(self, sequence: HologramSequence | None = None) -> None:
        self.sequence = sequence or HologramSequence()
        self._timings = self.sequence.timings

    def arrive(self) -> None:
        self.sequence.arrive()

    def dismiss(self) -> None:
        self.sequence.dismiss()

    def tick(self, dt: float) -> None:
        self.sequence.tick(dt)

    def snapshot(self) -> HologramSnapshot:
        return self.sequence.snapshot()
