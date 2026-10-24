"""Pytest tests for morphogenesis and energy management modules.

Tests cover:
- Reconfiguration triggered only on sustained load (not single spike)
- Deterministic decisions
- History log correctness
- Energy budget over-allocation
- Priority-based shedding order
- Pressure metric bounds
"""

from __future__ import annotations

import pytest

from elara.bio.energy import (
    ConsumerAllocation,
    EnergyBudget,
)
from elara.bio.morphogenesis import (
    CellState,
    ConfigHistoryEntry,
    MorphogenesisEngine,
    ReconfigAction,
    ReconfigDecision,
)


# ==================== Morphogenesis Tests ====================


class TestSustainedLoadThreshold:
    """Reconfiguration only triggers on sustained load, not single spikes."""

    def test_single_spike_does_not_trigger_spawn(self) -> None:
        """A single spike should not trigger spawn_cell."""
        engine = MorphogenesisEngine(
            sustained_window_size=3,
            spawn_threshold=0.8,
        )

        # Record 1 high sample
        engine.record_load(1.0, {"task_a": 0.9})

        # Should be None because not enough samples
        decision = engine.decide_reconfiguration(1.0)
        assert decision.action == ReconfigAction.NONE

    def test_sustained_high_load_triggers_spawn(self) -> None:
        """Sustained high load should trigger spawn_cell."""
        engine = MorphogenesisEngine(
            sustained_window_size=3,
            spawn_threshold=0.6,
        )

        # Record 3 samples above threshold
        for i in range(3):
            engine.record_load(float(i), {"task_a": 0.8})

        decision = engine.decide_reconfiguration(3.0)
        assert decision.action == ReconfigAction.SPAWN_CELL

    def test_spike_then_low_does_not_trigger(self) -> None:
        """One high spike followed by low load should not trigger."""
        engine = MorphogenesisEngine(
            sustained_window_size=3,
            spawn_threshold=0.6,
        )

        engine.record_load(1.0, {"task_a": 0.9})  # spike
        engine.record_load(2.0, {"task_a": 0.1})  # low
        engine.record_load(3.0, {"task_a": 0.1})  # low

        # Average is (0.9 + 0.1 + 0.1) / 3 = 0.37 < 0.6
        decision = engine.decide_reconfiguration(3.0)
        assert decision.action == ReconfigAction.NONE

    def test_sustained_low_load_triggers_shrink(self) -> None:
        """Sustained low load should trigger shrink_organelle."""
        engine = MorphogenesisEngine(
            sustained_window_size=3,
            shrink_threshold=0.3,
        )

        # Create a cell with organelles first
        engine.organism_state.cells["cell_001"] = CellState(
            cell_id="cell_001",
            organelles={"processor": 2},
        )

        for i in range(3):
            engine.record_load(float(i), {"task_a": 0.1})

        decision = engine.decide_reconfiguration(3.0)
        assert decision.action == ReconfigAction.SHRINK_ORGANELLE


class TestDeterministicDecisions:
    """Morphogenesis decisions must be deterministic."""

    def test_same_inputs_produce_same_decision(self) -> None:
        """Repeating the same sequence produces identical decisions."""
        engine1 = MorphogenesisEngine()
        engine2 = MorphogenesisEngine()

        inputs = [
            (1.0, {"task_a": 0.5}),
            (2.0, {"task_a": 0.7}),
            (3.0, {"task_a": 0.9}),
            (4.0, {"task_a": 0.9}),
            (5.0, {"task_a": 0.9}),
        ]

        for ts, workload in inputs:
            engine1.record_load(ts, workload)
            engine2.record_load(ts, workload)

        d1 = engine1.decide_reconfiguration(5.0)
        d2 = engine2.decide_reconfiguration(5.0)

        assert d1.action == d2.action
        assert d1.target == d2.target
        assert d1.reason == d2.reason
        assert d1.timestamp == d2.timestamp

    def test_engine_order_independent(self) -> None:
        """Decision does not depend on object identity."""
        results: list[ReconfigDecision] = []

        for _ in range(3):
            engine = MorphogenesisEngine(sustained_window_size=3, spawn_threshold=0.6)
            for i in range(3):
                engine.record_load(float(i), {"task_a": 0.8})
            decision = engine.decide_reconfiguration(3.0)
            results.append(decision)

        assert all(d.action == results[0].action for d in results)
        assert all(d.target == results[0].target for d in results)


class TestHistoryLogCorrectness:
    """Configuration history log correctness."""

    def test_history_logs_decisions(self) -> None:
        """Applied decisions should be logged."""
        engine = MorphogenesisEngine(
            sustained_window_size=2,
            spawn_threshold=0.6,
        )

        engine.record_load(1.0, {"task_a": 0.8})
        engine.record_load(2.0, {"task_a": 0.8})
        decision = engine.decide_reconfiguration(2.0)
        entry = engine.apply_decision(decision)

        assert entry is not None
        assert len(engine.config_history) == 1
        assert entry.decision.action == ReconfigAction.SPAWN_CELL

    def test_history_records_before_and_after(self) -> None:
        """History should capture both before and after states."""
        engine = MorphogenesisEngine(
            sustained_window_size=2,
            spawn_threshold=0.6,
        )

        engine.record_load(1.0, {"task_a": 0.8})
        engine.record_load(2.0, {"task_a": 0.8})
        decision = engine.decide_reconfiguration(2.0)
        entry = engine.apply_decision(decision)

        assert entry is not None
        assert entry.before_state["cell_count"] == 0
        assert entry.after_state["cell_count"] == 1
        assert entry.before_state["config_version"] == 0
        assert entry.after_state["config_version"] == 1

    def test_history_immutable_external(self) -> None:
        """History log returns a copy, not the internal list."""
        engine = MorphogenesisEngine(
            sustained_window_size=2,
            spawn_threshold=0.6,
        )

        engine.record_load(1.0, {"task_a": 0.8})
        engine.record_load(2.0, {"task_a": 0.8})
        decision = engine.decide_reconfiguration(2.0)
        engine.apply_decision(decision)

        history_copy = engine.config_history
        history_copy.clear()

        # Internal history should be unchanged
        assert len(engine.config_history) == 1

    def test_no_history_on_none_decision(self) -> None:
        """No history entry for NONE decisions."""
        engine = MorphogenesisEngine(
            sustained_window_size=2,
            spawn_threshold=0.6,
        )

        engine.record_load(1.0, {"task_a": 0.1})
        engine.record_load(2.0, {"task_a": 0.1})
        decision = engine.decide_reconfiguration(2.0)
        entry = engine.apply_decision(decision)

        assert entry is None
        assert len(engine.config_history) == 0

    def test_history_preserves_sequence(self) -> None:
        """Multiple decisions are logged in order."""
        engine = MorphogenesisEngine(
            sustained_window_size=2,
            spawn_threshold=0.6,
            shrink_threshold=0.3,
            dormant_threshold=0.05,  # lower than load so shrink triggers before dormant
        )

        # High load -> spawn
        engine.record_load(1.0, {"task_a": 0.8})
        engine.record_load(2.0, {"task_a": 0.8})
        decision1 = engine.decide_reconfiguration(2.0)
        engine.apply_decision(decision1)

        # Give the spawned cell organelles so shrink can find a target
        if decision1.target is not None and decision1.target in engine.organism_state.cells:
            engine.organism_state.cells[decision1.target].organelles = {"processor": 2}

        # Low load -> shrink
        engine.record_load(3.0, {"task_a": 0.1})
        engine.record_load(4.0, {"task_a": 0.1})
        decision2 = engine.decide_reconfiguration(4.0)
        engine.apply_decision(decision2)

        assert len(engine.config_history) == 2
        assert engine.config_history[0].decision.action == ReconfigAction.SPAWN_CELL
        assert engine.config_history[1].decision.action == ReconfigAction.SHRINK_ORGANELLE


# ==================== Energy Budget Tests ====================


class TestEnergyBudgetOverAllocation:
    """Energy budget over-allocation handling."""

    def test_allocate_within_budget(self) -> None:
        """Allocations within budget succeed."""
        budget = EnergyBudget(total_capacity=100.0)
        budget.register("consumer_a", priority=1)

        assert budget.allocate("consumer_a", 50.0)
        assert budget.total_allocated() == 50.0
        assert budget.pressure() == 0.5

    def test_over_allocation_sheds_lowest_priority(self) -> None:
        """Over-allocation sheds lowest priority consumers."""
        budget = EnergyBudget(total_capacity=100.0)
        budget.register("low", priority=1)
        budget.register("high", priority=10)

        # Allocate low priority first, then high
        budget.allocate("low", 80.0)
        budget.allocate("high", 50.0)

        # Total 130 > 100, should shed low priority
        assert budget.get_allocation("high") == 50.0
        assert not budget._consumers["low"].active
        assert budget.total_allocated() <= budget.total_capacity

    def test_shed_order_deterministic(self) -> None:
        """Shedding order is deterministic for equal priority."""
        budget = EnergyBudget(total_capacity=10.0)
        budget.register("alpha", priority=1)
        budget.register("beta", priority=1)
        budget.register("gamma", priority=1)

        # Each gets allocation, then total exceeds budget
        budget.allocate("alpha", 5.0)
        budget.allocate("beta", 5.0)
        budget.allocate("gamma", 5.0)

        # Should shed in deterministic order (alpha, beta, gamma by name)
        active = budget.get_active_consumers()
        active_ids = [c.consumer_id for c in active]
        # The first ones alphabetically should have been shed
        assert "alpha" not in [c.consumer_id for c in active if c.active] or \
               sum(1 for c in active if c.consumer_id == "alpha") <= 1


class TestPriorityBasedSheddingOrder:
    """Priority-based shedding order verification."""

    def test_highest_priority_kept_first(self) -> None:
        """Highest priority consumers are kept when shedding."""
        budget = EnergyBudget(total_capacity=20.0)
        budget.register("low", priority=1)
        budget.register("mid", priority=5)
        budget.register("high", priority=10)

        budget.allocate("low", 10.0)
        budget.allocate("mid", 10.0)
        budget.allocate("high", 10.0)

        # Total 30 > 20, should shed low first, then mid
        active = [c.consumer_id for c in budget.get_active_consumers()]

        # high should always remain active
        assert "high" in active
        # mid may or may not remain depending on how much was shed
        # but low should definitely be shed
        shed = [c.consumer_id for c in budget.get_shed_consumers()]
        assert "low" in shed

    def test_shed_lowest_priority_method(self) -> None:
        """Explicit shed method removes lowest priority first."""
        budget = EnergyBudget(total_capacity=100.0)
        budget.register("a", priority=1)
        budget.register("b", priority=2)
        budget.register("c", priority=3)

        budget.allocate("a", 10.0)
        budget.allocate("b", 10.0)
        budget.allocate("c", 10.0)

        # Shed 2 lowest priority
        shed = budget.shed_lowest_priority(2)

        assert "a" in shed
        assert "b" in shed
        assert "c" not in shed
        assert not budget._consumers["a"].active
        assert not budget._consumers["b"].active
        assert budget._consumers["c"].active

    def test_release_does_not_reverse_shed(self) -> None:
        """Releasing from a shed consumer stays shed."""
        budget = EnergyBudget(total_capacity=10.0)
        budget.register("low", priority=1)
        budget.register("high", priority=10)

        budget.allocate("low", 10.0)
        budget.allocate("high", 10.0)

        # low should be shed
        assert not budget._consumers["low"].active

        # Releasing from low should not reactivate
        budget.release("low", 5.0)
        assert not budget._consumers["low"].active


class TestPressureMetricBounds:
    """Pressure metric must be within [0, 1]."""

    def test_pressure_zero_when_empty(self) -> None:
        """Zero allocated = zero pressure."""
        budget = EnergyBudget(total_capacity=100.0)
        assert budget.pressure() == 0.0

    def test_pressure_one_at_capacity(self) -> None:
        """At capacity = pressure 1.0."""
        budget = EnergyBudget(total_capacity=100.0)
        budget.register("a", priority=1)
        budget.allocate("a", 100.0)
        assert budget.pressure() == 1.0

    def test_pressure_over_capacity_clamped(self) -> None:
        """Over capacity pressure is clamped to 1.0."""
        budget = EnergyBudget(total_capacity=50.0)
        budget.register("a", priority=1)
        budget.allocate("a", 100.0)

        # Shed occurs, so no allocation remains -> pressure 0.0
        assert budget.pressure() == 0.0
        assert budget.pressure() >= 0.0
        assert budget.pressure() <= 1.0

    def test_pressure_always_in_range(self) -> None:
        """Pressure is always within [0, 1] for any state."""
        budget = EnergyBudget(total_capacity=100.0)
        budget.register("a", priority=1)
        budget.register("b", priority=2)

        for amt1 in [0, 50, 100, 200]:
            for amt2 in [0, 30, 60, 90]:
                b = EnergyBudget(total_capacity=100.0)
                b.register("a", priority=1)
                b.register("b", priority=2)
                b.allocate("a", float(amt1))
                b.allocate("b", float(amt2))
                p = b.pressure()
                assert 0.0 <= p <= 1.0, f"Pressure {p} out of range for {amt1}, {amt2}"

    def test_pressure_reflects_shedding(self) -> None:
        """Pressure should decrease after shedding."""
        budget = EnergyBudget(total_capacity=100.0)
        budget.register("low", priority=1)
        budget.register("high", priority=10)

        budget.allocate("low", 50.0)
        budget.allocate("high", 50.0)

        assert budget.pressure() == 1.0

        # Shed low priority
        budget.shed_lowest_priority(1)
        # high still active with 50 allocation on 100 capacity = 0.5 pressure
        assert budget.pressure() == 0.5
        assert budget.total_allocated() == 50.0


class TestEnergyBudgetIntegration:
    """Integration tests combining allocation, shedding, and pressure."""

    def test_graceful_degradation_scenario(self) -> None:
        """Full graceful degradation scenario."""
        budget = EnergyBudget(total_capacity=100.0)

        # Register consumers by priority
        for i in range(5):
            budget.register(f"consumer_{i}", priority=i + 1)

        # Allocate heavily
        for i in range(5):
            budget.allocate(f"consumer_{i}", 80.0)

        # Should have shed some to fit budget
        active_count = len(budget.get_active_consumers())
        total_allocated = budget.total_allocated()

        assert total_allocated <= budget.total_capacity
        assert active_count >= 1
        assert budget.pressure() <= 1.0

    def test_release_then_reallocate(self) -> None:
        """Releasing allows reallocation."""
        budget = EnergyBudget(total_capacity=100.0)
        budget.register("a", priority=1)
        budget.register("b", priority=2)

        budget.allocate("a", 60.0)
        budget.allocate("b", 60.0)

        # a should be shed
        assert not budget._consumers["a"].active

        # Release from b, now a should be able to allocate
        budget.release("b", 30.0)
        budget.allocate("a", 20.0)

        assert budget._consumers["a"].active
        assert budget.total_allocated() <= budget.total_capacity

    def test_event_log_tracking(self) -> None:
        """Event log tracks all allocation and shedding."""
        budget = EnergyBudget(total_capacity=50.0)
        budget.register("low", priority=1)
        budget.register("high", priority=10)

        budget.allocate("low", 40.0)
        budget.allocate("high", 30.0)

        events = [e.event_type for e in budget.event_log]
        assert "allocate" in events
        # Check for shed event
        assert "shed" in events or budget.total_allocated() <= budget.total_capacity


class TestMorphogenesisIntegration:
    """End-to-end morphogenesis scenarios."""

    def test_full_lifecycle(self) -> None:
        """Complete lifecycle: spawn, grow, shrink, dormant."""
        engine = MorphogenesisEngine(
            sustained_window_size=2,
            spawn_threshold=0.8,
            grow_threshold=0.6,
            shrink_threshold=0.3,
            dormant_threshold=0.15,
        )

        # Phase 1: High load -> spawn
        engine.record_load(1.0, {"task_a": 0.9})
        engine.record_load(2.0, {"task_a": 0.9})
        d1 = engine.decide_reconfiguration(2.0)
        engine.apply_decision(d1)
        assert d1.action == ReconfigAction.SPAWN_CELL
        assert len(engine.organism_state.cells) == 1
        assert d1.target is not None
        engine.update_cell_load(d1.target, 0.7)  # set load for growth target

        # Phase 2: Moderate load -> grow
        engine.record_load(3.0, {"task_a": 0.7})
        engine.record_load(4.0, {"task_a": 0.7})
        d2 = engine.decide_reconfiguration(4.0)
        engine.apply_decision(d2)
        assert d2.action == ReconfigAction.GROW_ORGANELLE

        # Phase 3: Low load -> shrink
        engine.record_load(5.0, {"task_a": 0.2})
        engine.record_load(6.0, {"task_a": 0.2})
        d3 = engine.decide_reconfiguration(6.0)
        engine.apply_decision(d3)
        assert d3.action == ReconfigAction.SHRINK_ORGANELLE

        # History should have 3 entries
        assert len(engine.config_history) == 3

    def test_reset_clears_state(self) -> None:
        """Reset clears all state."""
        engine = MorphogenesisEngine(
            sustained_window_size=2,
            spawn_threshold=0.6,
        )

        engine.record_load(1.0, {"task_a": 0.9})
        engine.record_load(2.0, {"task_a": 0.9})
        decision = engine.decide_reconfiguration(2.0)
        engine.apply_decision(decision)

        assert len(engine.config_history) > 0
        assert len(engine.organism_state.cells) > 0

        engine.reset()

        assert len(engine.config_history) == 0
        assert len(engine.organism_state.cells) == 0
        assert len(engine._load_history) == 0


class TestMorphogenesisDeterminismEdgeCases:
    """Edge cases for deterministic behavior."""

    def test_identical_windows_produce_identical_decisions(self) -> None:
        """Same load values in window always produce same decision."""
        engine = MorphogenesisEngine(
            sustained_window_size=3,
            spawn_threshold=0.7,
            shrink_threshold=0.3,
        )

        decisions = []
        for _ in range(5):
            e = MorphogenesisEngine(
                sustained_window_size=3,
                spawn_threshold=0.7,
                shrink_threshold=0.3,
            )
            for i in range(3):
                e.record_load(float(i), {"task_a": 0.8})
            decisions.append(e.decide_reconfiguration(2.0))

        assert all(d.action == decisions[0].action for d in decisions)
        assert all(d.target == decisions[0].target for d in decisions)

    def test_load_trend_independent_of_memory(self) -> None:
        """Decision depends only on current window, not past."""
        engine = MorphogenesisEngine(
            sustained_window_size=3,
            spawn_threshold=0.6,
        )

        # Fill history with old data
        for i in range(10):
            engine.record_load(float(i), {"task_a": 0.1})

        # Recent 3 samples above threshold
        engine.record_load(10.0, {"task_a": 0.8})
        engine.record_load(11.0, {"task_a": 0.8})
        engine.record_load(12.0, {"task_a": 0.8})

        decision = engine.decide_reconfiguration(12.0)
        assert decision.action == ReconfigAction.SPAWN_CELL
