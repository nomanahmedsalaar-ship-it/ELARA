"""Tests for bio cell and organelle modules."""

from __future__ import annotations

import pytest

from elara.bio.cell import BioCell, CellRegistry, CellState
from elara.bio.organelle import (
    CommunicationOrganelle,
    ImmuneOrganelle,
    MemoryOrganelle,
    Organelle,
    ProcessingOrganelle,
)


# =========================================================================
# Organelle tests
# =========================================================================

class TestOrganelleBase:
    def test_defaults(self):
        o = Organelle(name="x", kind="generic")
        assert o.capacity == 1.0
        assert o.workload == 0.0
        assert o.utilization() == 0.0
        assert o.metadata == {}

    def test_utilization_under_capacity(self):
        o = Organelle(capacity=10.0, workload=3.0)
        assert o.utilization() == pytest.approx(0.3)

    def test_utilization_capped_at_one(self):
        o = Organelle(capacity=1.0, workload=5.0)
        assert o.utilization() == 1.0

    def test_utilization_zero_capacity(self):
        o = Organelle(capacity=0.0, workload=0.0)
        assert o.utilization() == 0.0
        o2 = Organelle(capacity=0.0, workload=1.0)
        assert o2.utilization() == 1.0

    def test_base_process(self):
        o = Organelle(workload=1.0)
        result = o.process({})
        assert result["status"] == "handled"
        assert o.workload == pytest.approx(0.9)

    def test_workload_floor(self):
        o = Organelle(workload=0.0)
        o.process({})
        assert o.workload == 0.0


class TestMemoryOrganelle:
    def test_write_and_read(self):
        m = MemoryOrganelle()
        assert m.kind == "memory"
        res = m.process({"action": "write", "key": "a", "value": 42})
        assert res["status"] == "stored"
        r2 = m.process({"action": "read", "key": "a"})
        assert r2["value"] == 42

    def test_delete(self):
        m = MemoryOrganelle()
        m.process({"action": "write", "key": "x", "value": 1})
        m.process({"action": "delete", "key": "x"})
        r = m.process({"action": "read", "key": "x"})
        assert r["value"] is None

    def test_workload_accumulates(self):
        m = MemoryOrganelle(capacity=10.0)
        for _ in range(5):
            m.process({"action": "write", "key": "k", "value": 1})
        assert m.workload == pytest.approx(0.5)

    def test_unknown_action(self):
        m = MemoryOrganelle()
        r = m.process({"action": "explode"})
        assert r["status"] == "unknown_action"


class TestProcessingOrganelle:
    def test_compute(self):
        p = ProcessingOrganelle()
        r = p.process({"expression": "2+2", "duration": 3})
        assert r["status"] == "computed"
        assert r["result"] == "2+2"

    def test_workload_scales_with_duration(self):
        p = ProcessingOrganelle(capacity=10.0)
        p.process({"duration": 5})
        assert p.workload == pytest.approx(1.0)

    def test_workload_capped_by_capacity(self):
        p = ProcessingOrganelle(capacity=0.5)
        p.process({"duration": 100})
        assert p.workload == pytest.approx(0.5)


class TestCommunicationOrganelle:
    def test_send(self):
        c = CommunicationOrganelle()
        r = c.process({"direction": "out", "message": {"hello": True}})
        assert r["status"] == "queued_out"
        assert len(c.outgoing) == 1

    def test_receive(self):
        c = CommunicationOrganelle()
        r = c.process({"direction": "in", "message": {"data": 1}})
        assert r["status"] == "received"

    def test_workload_different_directions(self):
        c = CommunicationOrganelle(capacity=10.0)
        c.process({"direction": "out", "message": {}})
        c.process({"direction": "in", "message": {}})
        assert c.workload == pytest.approx(0.25)


class TestImmuneOrganelle:
    def test_scan(self):
        i = ImmuneOrganelle()
        r = i.process({"action": "scan"})
        assert r["status"] == "scan_complete"
        assert r["threats"] == 0

    def test_flag_and_clear(self):
        i = ImmuneOrganelle()
        i.process({"action": "flag", "threat": {"id": 1}})
        assert len(i.threat_log) == 1
        i.process({"action": "clear"})
        assert len(i.threat_log) == 0

    def test_scan_reports_threats(self):
        i = ImmuneOrganelle()
        i.process({"action": "flag", "threat": {"id": 1}})
        i.process({"action": "flag", "threat": {"id": 2}})
        r = i.process({"action": "scan"})
        assert r["threats"] == 2


# =========================================================================
# BioCell lifecycle tests
# =========================================================================

class TestCellLifecycle:
    def test_default_state_is_birth(self):
        c = BioCell(id="1")
        assert c.state is CellState.BIRTH

    def test_birth_to_active(self):
        c = BioCell(id="1")
        c.activate()
        assert c.state is CellState.ACTIVE

    def test_active_to_dormant_and_back(self):
        c = BioCell(id="1")
        c.activate()
        c.dormancy()
        assert c.state is CellState.DORMANT
        c.activate()
        assert c.state is CellState.ACTIVE

    def test_active_to_quarantine_and_back(self):
        c = BioCell(id="1")
        c.activate()
        c.quarantine()
        assert c.state is CellState.QUARANTINED
        c.activate()
        assert c.state is CellState.ACTIVE

    def test_any_state_to_deceased(self):
        for transition in [
            lambda c: None,  # from BIRTH
            lambda c: c.activate(),
            lambda c: c.activate() or c.dormancy(),
            lambda c: c.activate() or c.quarantine(),
        ]:
            c = BioCell(id="1")
            transition(c)
            c.demise()
            assert c.state is CellState.DECEASED

    def test_birth_from_deceased_reborn(self):
        c = BioCell(id="1")
        c.activate()
        c.demise()
        c.birth()
        assert c.state is CellState.BIRTH

    def test_deceased_is_terminal(self):
        c = BioCell(id="1")
        c.demise()
        with pytest.raises(ValueError, match="Cannot transition"):
            c.activate()

    def test_birth_to_dormant_invalid(self):
        c = BioCell(id="1")
        with pytest.raises(ValueError, match="Cannot transition"):
            c.dormancy()

    def test_birth_to_quarantine_invalid(self):
        c = BioCell(id="1")
        with pytest.raises(ValueError, match="Cannot transition"):
            c.quarantine()

    def test_dormant_to_quarantine_invalid(self):
        c = BioCell(id="1")
        c.activate()
        c.dormancy()
        with pytest.raises(ValueError, match="Cannot transition"):
            c.quarantine()

    def test_birth_idempotent(self):
        c = BioCell(id="1")
        c.birth()
        assert c.state is CellState.BIRTH

    def test_birth_from_active_invalid(self):
        c = BioCell(id="1")
        c.activate()
        with pytest.raises(ValueError, match="Can only birth"):
            c.birth()


# =========================================================================
# BioCell organelle management
# =========================================================================

class TestCellOrganelles:
    def test_add_and_list(self):
        c = BioCell(id="1")
        mem = MemoryOrganelle()
        c.add_organelle(mem)
        assert len(c.list_organelles()) == 1
        assert c.list_organelles()[0] is mem

    def test_remove(self):
        c = BioCell(id="1")
        mem = MemoryOrganelle()
        c.add_organelle(mem)
        removed = c.remove_organelle(mem.id)
        assert removed is mem
        assert len(c.list_organelles()) == 0

    def test_remove_missing(self):
        c = BioCell(id="1")
        assert c.remove_organelle("nonexistent") is None

    def test_find_by_kind(self):
        c = BioCell(id="1")
        c.add_organelle(MemoryOrganelle())
        c.add_organelle(ProcessingOrganelle())
        c.add_organelle(MemoryOrganelle())
        assert len(c.find_organelle("memory")) == 2
        assert len(c.find_organelle("processing")) == 1
        assert len(c.find_organelle("immune")) == 0

    def test_add_to_deceased_raises(self):
        c = BioCell(id="1")
        c.demise()
        with pytest.raises(RuntimeError, match="deceased"):
            c.add_organelle(Organelle())

    def test_remove_from_deceased_raises(self):
        c = BioCell(id="1")
        mem = MemoryOrganelle()
        c.add_organelle(mem)
        c.activate()
        c.demise()
        with pytest.raises(RuntimeError, match="deceased"):
            c.remove_organelle(mem.id)


# =========================================================================
# BioCell message routing
# =========================================================================

class TestCellMessageRouting:
    def test_route_to_kind(self):
        c = BioCell(id="1")
        mem = MemoryOrganelle()
        proc = ProcessingOrganelle()
        c.add_organelle(mem)
        c.add_organelle(proc)
        results = c.process_message({"action": "write", "key": "x", "value": 1}, organelle_kind="memory")
        assert len(results) == 1
        assert results[0]["status"] == "stored"

    def test_route_to_all(self):
        c = BioCell(id="1")
        mem = MemoryOrganelle()
        proc = ProcessingOrganelle()
        c.add_organelle(mem)
        c.add_organelle(proc)
        results = c.process_message({})
        assert len(results) == 2

    def test_route_deceased_raises(self):
        c = BioCell(id="1")
        c.demise()
        with pytest.raises(RuntimeError, match="deceased"):
            c.process_message({})

    def test_route_empty_cell(self):
        c = BioCell(id="1")
        results = c.process_message({})
        assert results == []

    def test_memory_round_trip_via_cell(self):
        c = BioCell(id="1")
        mem = MemoryOrganelle()
        c.add_organelle(mem)
        c.process_message({"action": "write", "key": "k", "value": 99}, organelle_kind="memory")
        r = c.process_message({"action": "read", "key": "k"}, organelle_kind="memory")
        assert r[0]["value"] == 99


# =========================================================================
# BioCell health
# =========================================================================

class TestCellHealth:
    def test_birth_health_is_100(self):
        c = BioCell(id="1")
        assert c.health() == 100.0

    def test_deceased_health_is_0(self):
        c = BioCell(id="1")
        c.demise()
        assert c.health() == 0.0

    def test_no_organelles_active(self):
        c = BioCell(id="1")
        c.activate()
        assert c.health() == 50.0

    def test_full_capacity_low_health(self):
        c = BioCell(id="1")
        c.activate()
        o = ProcessingOrganelle(capacity=1.0)
        o.workload = 1.0
        c.add_organelle(o)
        assert c.health() == 0.0

    def test_idle_organelles_high_health(self):
        c = BioCell(id="1")
        c.activate()
        c.add_organelle(ProcessingOrganelle(capacity=10.0))
        assert c.health() == pytest.approx(100.0)

    def test_quarantine_penalizes_health(self):
        c = BioCell(id="1")
        c.activate()
        c.add_organelle(ProcessingOrganelle(capacity=10.0))
        c.quarantine()
        h = c.health()
        assert h == pytest.approx(50.0)

    def test_dormant_floor(self):
        c = BioCell(id="1")
        c.activate()
        o = ProcessingOrganelle(capacity=1.0)
        o.workload = 0.8
        c.add_organelle(o)
        c.dormancy()
        h = c.health()
        assert h >= 25.0


# =========================================================================
# CellRegistry tests
# =========================================================================

class TestCellRegistry:
    def test_register_and_get(self):
        reg = CellRegistry()
        c = BioCell(id="r1", name="test")
        reg.register(c)
        assert reg.get("r1") is c

    def test_get_missing(self):
        reg = CellRegistry()
        assert reg.get("missing") is None

    def test_deregister(self):
        reg = CellRegistry()
        c = BioCell(id="r1")
        reg.register(c)
        removed = reg.deregister("r1")
        assert removed is c
        assert reg.get("r1") is None

    def test_deregister_missing(self):
        reg = CellRegistry()
        assert reg.deregister("x") is None

    def test_list_active(self):
        reg = CellRegistry()
        c1 = BioCell(id="1")
        c2 = BioCell(id="2")
        c1.activate()
        reg.register(c1)
        reg.register(c2)
        active = reg.list_active()
        assert len(active) == 1
        assert active[0] is c1

    def test_list_all(self):
        reg = CellRegistry()
        c1 = BioCell(id="1")
        c2 = BioCell(id="2")
        c1.activate()
        reg.register(c1)
        reg.register(c2)
        assert len(reg.list_all()) == 2

    def test_find_by_kind(self):
        reg = CellRegistry()
        c1 = BioCell(id="1", kind="worker")
        c2 = BioCell(id="2", kind="manager")
        reg.register(c1)
        reg.register(c2)
        assert len(reg.find_by_kind("worker")) == 1
        assert len(reg.find_by_kind("manager")) == 1
        assert len(reg.find_by_kind("unknown")) == 0

    def test_find_by_state(self):
        reg = CellRegistry()
        c1 = BioCell(id="1")
        c2 = BioCell(id="2")
        c2.activate()
        reg.register(c1)
        reg.register(c2)
        assert len(reg.find_by_state(CellState.BIRTH)) == 1
        assert len(reg.find_by_state(CellState.ACTIVE)) == 1

    def test_overwrite_registration(self):
        reg = CellRegistry()
        c1 = BioCell(id="1")
        c2 = BioCell(id="1")
        reg.register(c1)
        reg.register(c2)
        assert reg.get("1") is c2
