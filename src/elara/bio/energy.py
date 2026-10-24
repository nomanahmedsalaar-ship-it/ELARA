"""Energy budget management for ELARA Phase 9 bio-cell organism.

Priority-based energy allocation, graceful degradation, and pressure metrics.
Pure stdlib, no external deps.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ConsumerAllocation:
    """Tracks allocation for a single consumer."""

    consumer_id: str
    priority: int
    amount: float = 0.0
    active: bool = True


@dataclass
class EnergyEvent:
    """Audit log entry for energy operations."""

    timestamp: float
    event_type: str  # 'allocate', 'release', 'shed'
    consumer_id: str
    amount: float
    note: str = ""


class EnergyBudget:
    """Priority-based energy budget with graceful degradation.

    Consumers are allocated energy up to the total budget.
    When over budget, lower priority consumers are shed first.
    Graceful degradation policy releases consumers in priority order.

    Attributes:
        total_capacity: Total energy budget available.
        minimum_survival: Minimum energy per active consumer.
    """

    def __init__(
        self,
        total_capacity: float = 100.0,
        minimum_survival: float = 1.0,
    ) -> None:
        """Initialize energy budget.

        Args:
            total_capacity: Total energy available.
            minimum_survival: Minimum energy per active consumer.
        """
        self.total_capacity = total_capacity
        self.minimum_survival = minimum_survival
        self._consumers: dict[str, ConsumerAllocation] = {}
        self._event_log: list[EnergyEvent] = []
        self._current_time: float = 0.0

    @property
    def consumers(self) -> dict[str, ConsumerAllocation]:
        """Return current consumer allocations."""
        return dict(self._consumers)

    @property
    def event_log(self) -> list[EnergyEvent]:
        """Return the energy event log."""
        return list(self._event_log)

    def reset(self) -> None:
        """Reset state for fresh testing."""
        self._consumers.clear()
        self._event_log.clear()
        self._current_time = 0.0

    def register(
        self,
        consumer_id: str,
        priority: int,
    ) -> None:
        """Register a new consumer for energy allocation.

        Args:
            consumer_id: Unique identifier for the consumer.
            priority: Priority level (higher = more important).
        """
        if consumer_id not in self._consumers:
            self._consumers[consumer_id] = ConsumerAllocation(
                consumer_id=consumer_id,
                priority=priority,
            )

    def allocate(
        self,
        consumer_id: str,
        amount: float,
        timestamp: float | None = None,
    ) -> bool:
        """Allocate energy to a consumer.

        If over budget, performs graceful degradation: lowest priority
        consumers are shed first to make room.

        Args:
            consumer_id: The consumer to allocate to.
            amount: Amount of energy to allocate.
            timestamp: Optional timestamp for the event log.

        Returns:
            True if allocation succeeded, False if consumer unknown.
        """
        if timestamp is not None:
            self._current_time = timestamp

        if consumer_id not in self._consumers:
            self._event_log.append(
                EnergyEvent(
                    timestamp=self._current_time,
                    event_type="allocate",
                    consumer_id=consumer_id,
                    amount=amount,
                    note="consumer not found",
                )
            )
            return False

        self._consumers[consumer_id].amount += amount

        # Reactivate if consumer was shed but is now receiving allocation
        if not self._consumers[consumer_id].active:
            self._consumers[consumer_id].active = True

        # Check for over-budget condition and shed if needed
        self._enforce_budget()

        self._event_log.append(
            EnergyEvent(
                timestamp=self._current_time,
                event_type="allocate",
                consumer_id=consumer_id,
                amount=amount,
            )
        )
        return True

    def release(
        self,
        consumer_id: str,
        amount: float,
        timestamp: float | None = None,
    ) -> None:
        """Release energy from a consumer.

        Args:
            consumer_id: The consumer to release from.
            amount: Amount of energy to release.
            timestamp: Optional timestamp for the event log.
        """
        if timestamp is not None:
            self._current_time = timestamp

        if consumer_id in self._consumers:
            consumer = self._consumers[consumer_id]
            consumer.amount = max(0.0, consumer.amount - amount)

            self._event_log.append(
                EnergyEvent(
                    timestamp=self._current_time,
                    event_type="release",
                    consumer_id=consumer_id,
                    amount=amount,
                )
            )

    def _enforce_budget(self) -> None:
        """Enforce budget by shedding lowest-priority consumers first."""
        total_allocated = self.total_allocated()
        if total_allocated <= self.total_capacity:
            return

        # Shed lowest priority consumers until within budget
        # Sort by (priority ascending, consumer_id ascending) for determinism
        sorted_consumers = sorted(
            [c for c in self._consumers.values() if c.active],
            key=lambda c: (c.priority, c.consumer_id),
        )

        for consumer in sorted_consumers:
            if self.total_allocated() <= self.total_capacity:
                break

            if consumer.amount > 0:
                # Shed this consumer's allocation
                shed_amount = consumer.amount
                consumer.amount = 0.0
                consumer.active = False

                self._event_log.append(
                    EnergyEvent(
                        timestamp=self._current_time,
                        event_type="shed",
                        consumer_id=consumer.consumer_id,
                        amount=shed_amount,
                        note=f"Budget exceeded ({total_allocated:.2f} > {self.total_capacity:.2f})",
                    )
                )

    def total_allocated(self) -> float:
        """Sum of all currently allocated energy."""
        return sum(c.amount for c in self._consumers.values() if c.active)

    def pressure(self) -> float:
        """Compute pressure metric in [0, 1].

        0 = fully under budget, 1 = at or over capacity.

        Returns:
            Pressure value clamped to [0.0, 1.0].
        """
        if self.total_capacity <= 0:
            return 1.0

        allocated = self.total_allocated()
        pressure = allocated / self.total_capacity

        # Clamp to [0, 1]
        return max(0.0, min(1.0, pressure))

    def shed_lowest_priority(self, count: int = 1) -> list[str]:
        """Gracefully shed lowest-priority consumers.

        Args:
            count: Number of consumers to shed.

        Returns:
            List of shed consumer IDs.
        """
        # Sort by (priority ascending, consumer_id ascending)
        sorted_consumers = sorted(
            [c for c in self._consumers.values() if c.active],
            key=lambda c: (c.priority, c.consumer_id),
        )

        shed_ids: list[str] = []
        for consumer in sorted_consumers[:count]:
            if consumer.active:
                consumer.active = False
                shed_amount = consumer.amount
                consumer.amount = 0.0

                self._event_log.append(
                    EnergyEvent(
                        timestamp=self._current_time,
                        event_type="shed",
                        consumer_id=consumer.consumer_id,
                        amount=shed_amount,
                        note="Graceful degradation",
                    )
                )
                shed_ids.append(consumer.consumer_id)

        return shed_ids

    def get_active_consumers(self) -> list[ConsumerAllocation]:
        """Get list of active consumers sorted by priority (high first)."""
        active = [c for c in self._consumers.values() if c.active]
        # Sort by priority descending, then consumer_id ascending
        return sorted(active, key=lambda c: (-c.priority, c.consumer_id))

    def get_shed_consumers(self) -> list[ConsumerAllocation]:
        """Get list of shed consumers."""
        return [c for c in self._consumers.values() if not c.active]

    def get_allocation(self, consumer_id: str) -> float:
        """Get current allocation for a consumer.

        Args:
            consumer_id: The consumer identifier.

        Returns:
            Current energy allocation, 0.0 if unknown.
        """
        if consumer_id in self._consumers:
            return self._consumers[consumer_id].amount
        return 0.0

    def state_snapshot(self) -> dict[str, Any]:
        """Get a snapshot of the current energy budget state."""
        return {
            "total_capacity": self.total_capacity,
            "total_allocated": self.total_allocated(),
            "pressure": self.pressure(),
            "active_count": len(self.get_active_consumers()),
            "shed_count": len(self.get_shed_consumers()),
            "consumers": {
                cid: {
                    "priority": c.priority,
                    "amount": c.amount,
                    "active": c.active,
                }
                for cid, c in self._consumers.items()
            },
        }
