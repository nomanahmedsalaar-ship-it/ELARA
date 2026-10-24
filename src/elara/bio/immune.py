"""
Immune system for ELARA.

Provides anomaly detection based on per-cell communication metrics.
Designed for deterministic, run‑time testing without external deps.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Callable, Dict, List, Tuple


def _utcnow() -> datetime:
    return datetime.utcnow()

# Threshold settings – deterministic for tests
MESSAGE_RATE_THRESHOLD = 0.5        # messages per second (>5 per 10s) is anomalous
ERROR_RATE_THRESHOLD = 0.5          # >50% error messages considered anomalous
RELEASE_WINDOW = timedelta(seconds=30)  # quarantine duration

@dataclass
class CellStats:
    msg_timestamps: List[datetime] = field(default_factory=list)
    error_timestamps: List[datetime] = field(default_factory=list)

class ImmuneSystem:
    def __init__(self, now: Callable[[], datetime] | None = None):
        # Use a function returning current time for deterministic testing
        self._now_func = now or _utcnow
        self._stats: Dict[str, CellStats] = {}
        self._quarantined: Dict[str, datetime] = {}  # cell -> release time
        self._ledger: List[Tuple[datetime, str, str]] = []  # time, cell, note

    def _now(self) -> datetime:
        return self._now_func()

    def _cleanup(self, cell: str) -> None:
        nows = self._now()
        stats = self._stats.setdefault(cell, CellStats())
        # keep last 10 seconds only
        window_start = nows - timedelta(seconds=10)
        stats.msg_timestamps = [t for t in stats.msg_timestamps if t >= window_start]
        stats.error_timestamps = [t for t in stats.error_timestamps if t >= window_start]

    def record_message(self, cell: str, is_error: bool = False) -> None:
        """Record a message sent by *cell*.
        Flag anomaly if thresholds breached.
        """
        now = self._now()
        stats = self._stats.setdefault(cell, CellStats())
        stats.msg_timestamps.append(now)
        if is_error:
            stats.error_timestamps.append(now)
        self._cleanup(cell)
        # evaluate
        msg_rate = len(stats.msg_timestamps) / 10.0
        if msg_rate > MESSAGE_RATE_THRESHOLD:
            self._flag(cell, f"message rate {msg_rate:.2f} > {MESSAGE_RATE_THRESHOLD}")
        error_rate = (len(stats.error_timestamps) / len(stats.msg_timestamps)) if stats.msg_timestamps else 0
        if error_rate > ERROR_RATE_THRESHOLD:
            self._flag(cell, f"error rate {error_rate:.2f} > {ERROR_RATE_THRESHOLD}")

    def _flag(self, cell: str, note: str) -> None:
        now = self._now()
        if cell not in self._quarantined:
            self.quarantine(cell)
        self._ledger.append((now, cell, note))

    def quarantine(self, cell: str) -> None:
        release_time = self._now() + RELEASE_WINDOW
        self._quarantined[cell] = release_time
        self._ledger.append((release_time, cell, "quarantined"))

    def release(self, cell: str) -> None:
        self._quarantined.pop(cell, None)
        self._ledger.append((self._now(), cell, "released"))

    def is_quarantined(self, cell: str) -> bool:
        release = self._quarantined.get(cell)
        if release and self._now() >= release:
            self.release(cell)
            return False
        return release is not None

    def query_ledger(self, cell: str | None = None) -> List[Tuple[datetime, str, str]]:
        if cell is None:
            return list(self._ledger)
        return [e for e in self._ledger if e[1] == cell]
