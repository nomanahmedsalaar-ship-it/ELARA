"""Tests for Phase 10 — Cortex master orchestration cell.

Covers:
- Goal decomposition (capability inference, subtask splitting)
- Child cell spawning (ephemeral cells, reaping)
- Cross-cell workflow state management (execution, failure, cancellation)
- Capability router integration (Cortex plans, Orchestrator executes)
- Energy budget + immune system reporting
- Morphogenesis scaling requests
- Health/monitoring colony report
"""

from __future__ import annotations

import pytest

from elara.bio.cell import BioCell, CellKind, CellRegistry, CellState
from elara.bio.cortex import (
    CortexCell,
    PlanningOrganelle,
    SubTask,
    Workflow,
    WorkflowState,
    infer_capability,
    split_subtasks,
)
from elara.bio.energy import EnergyBudget
from elara.bio.immune import ImmuneSystem
from elara.bio.integration import CellOrchestrator
from elara.bio.morphogenesis import MorphogenesisEngine, ReconfigAction


# ===========================================================================
# Fixtures / helpers
# ===========================================================================

def _make_cell(cell_id: str, kind: CellKind, active: bool = True) -> BioCell:
    cell = BioCell(id=cell_id, name=cell_id, kind=kind.value)
    if active:
        cell.activate()
    return cell


def _colony_with_kinds(*kinds: CellKind) -> tuple[CellOrchestrator, dict[str, BioCell]]:
    """Build an orchestrator with one active cell per given kind."""
    registry = CellRegistry()
    orch = CellOrchestrator(registry=registry)
    cells: dict[str, BioCell] = {}
    for kind in kinds:
        cell = _make_cell(f"cell-{kind.value}", kind)
        orch.register_cell(cell)
        cells[kind.value] = cell
    return orch, cells


def _full_colony() -> tuple[CellOrchestrator, dict[str, BioCell]]:
    return _colony_with_kinds(
        CellKind.EXECUTOR,
        CellKind.ARTISAN,
        CellKind.SCOUT,
        CellKind.HIPPOCAMPUS,
        CellKind.CREATOR,
        CellKind.QUALITY,
        CellKind.LIMB,
        CellKind.SENSORY,
    )


def _cortex(*kinds: CellKind, **kwargs) -> CortexCell:
    """Cortex wired to a colony populated with the given kinds."""
    orch, _ = _colony_with_kinds(*kinds)
    return CortexCell(id=kwargs.pop("id", "cortex-test"), orchestrator=orch, **kwargs)


# ===========================================================================
# Capability inference
# ===========================================================================

class TestInferCapability:
    def test_research_keywords(self):
        for phrase in (
            "research the latest APIs",
            "search the web for python",
            "look up the docs",
            "investigate the bug",
        ):
            cap, kind = infer_capability(phrase)
            assert cap == "research", phrase
            assert kind is CellKind.SCOUT, phrase

    def test_coding_keywords(self):
        for phrase in (
            "implement a parser",
            "write a function",
            "build the widget",
            "refactor the module",
        ):
            cap, kind = infer_capability(phrase)
            assert cap == "coding", phrase
            assert kind is CellKind.ARTISAN, phrase

    def test_youtube_keywords(self):
        cap, kind = infer_capability("upload a youtube video")
        assert cap == "youtube"
        assert kind is CellKind.CREATOR

    def test_memory_keywords(self):
        cap, kind = infer_capability("remember this decision")
        assert cap == "memory"
        assert kind is CellKind.HIPPOCAMPUS

    def test_verification_keywords(self):
        cap, kind = infer_capability("verify the build passes")
        assert cap == "verification"
        assert kind is CellKind.QUALITY

    def test_device_keywords(self):
        cap, kind = infer_capability("check the bluetooth device")
        assert cap == "device_management"
        assert kind is CellKind.LIMB

    def test_sensory_keywords(self):
        cap, kind = infer_capability("transcribe the voice memo")
        assert cap == "perception"
        assert kind is CellKind.SENSORY

    def test_execution_fallback(self):
        cap, kind = infer_capability("run the backup job")
        assert cap == "task_execution"
        assert kind is CellKind.EXECUTOR

    def test_unknown_defaults_to_executor(self):
        cap, kind = infer_capability("blah blah nothing matches")
        assert cap == "task_execution"
        assert kind is CellKind.EXECUTOR

    def test_first_keyword_group_wins(self):
        # "research" is checked before "coding", so research phrase wins
        cap, kind = infer_capability("research the code and then implement it")
        assert cap == "research"
        assert kind is CellKind.SCOUT


# ===========================================================================
# Subtask splitting
# ===========================================================================

class TestSplitSubtasks:
    def test_single_phrase(self):
        assert split_subtasks("write a function") == ["write a function"]

    def test_newline_split(self):
        result = split_subtasks("research docs\nimplement it\ntest it")
        assert result == ["research docs", "implement it", "test it"]

    def test_semicolon_split(self):
        result = split_subtasks("research; implement; test")
        assert result == ["research", "implement", "test"]

    def test_then_boundary(self):
        result = split_subtasks("research the docs then implement it")
        assert result == ["research the docs", "implement it"]

    def test_after_boundary(self):
        result = split_subtasks("implement it after research")
        assert result == ["implement it", "research"]

    def test_and_then_boundary(self):
        result = split_subtasks("research and then implement")
        assert result == ["research", "implement"]

    def test_empty_returns_empty(self):
        assert split_subtasks("") == []
        assert split_subtasks("   ") == []

    def test_dedupes_duplicates(self):
        result = split_subtasks("implement it\nimplement it")
        assert result == ["implement it"]

    def test_strips_whitespace(self):
        result = split_subtasks("  hello world  ")
        assert result == ["hello world"]


# ===========================================================================
# Planning organelle
# ===========================================================================

class TestPlanningOrganelle:
    def test_decompose_action(self):
        o = PlanningOrganelle()
        res = o.process({"action": "decompose", "goal": "research then implement"})
        assert res["status"] == "decomposed"
        assert res["count"] == 2
        assert o.decompositions == ["research then implement"]

    def test_classify_action(self):
        o = PlanningOrganelle()
        res = o.process({"action": "classify", "goal": "write a function"})
        assert res["status"] == "classified"
        assert res["capability"] == "coding"
        assert res["cell_kind"] == "artisan"

    def test_unknown_action(self):
        o = PlanningOrganelle()
        assert o.process({"action": "explode"})["status"] == "unknown_action"

    def test_workload_accumulates(self):
        o = PlanningOrganelle(capacity=10.0)
        o.process({"action": "classify", "goal": "x"})
        assert o.workload > 0


# ===========================================================================
# Cortex cell construction & lifecycle
# ===========================================================================

class TestCortexConstruction:
    def test_kind_is_cortex(self):
        c = _cortex()
        assert c.kind == CellKind.CORTEX.value
        assert c.kind == "cortex"

    def test_starts_in_birth_then_startup_activates(self):
        c = _cortex()
        assert c.state is CellState.BIRTH
        c.startup()
        assert c.state is CellState.ACTIVE

    def test_registers_with_orchestrator_registry(self):
        c = _cortex()
        c.startup()
        assert c.orchestrator.get_cell(c.id) is c

    def test_registers_with_external_registry(self):
        c = _cortex()
        external = CellRegistry()
        c.register_with_colony(external)
        assert external.get(c.id) is c

    def test_startup_is_idempotent(self):
        c = _cortex()
        c.startup()
        c.startup()  # should not raise
        assert c.state is CellState.ACTIVE

    def test_has_planning_organelle(self):
        c = _cortex()
        assert c.planning.kind == "planning"
        assert any(o.kind == "planning" for o in c.list_organelles())

    def test_capabilities_are_cortex(self):
        c = _cortex()
        caps = CellKind.CORTEX
        assert "orchestration" in __import__(
            "elara.bio.cell", fromlist=["get_capabilities_for_cell_kind"]
        ).get_capabilities_for_cell_kind(caps)

    def test_auto_generated_id(self):
        c = CortexCell()
        assert c.id.startswith("cortex_")
        assert len(c.id) > 8


# ===========================================================================
# Goal decomposition
# ===========================================================================

class TestDecomposition:
    def test_single_subtask(self):
        c = _cortex()
        subtasks = c.decompose_goal("implement a parser")
        assert len(subtasks) == 1
        assert subtasks[0].capability == "coding"
        assert subtasks[0].cell_kind is CellKind.ARTISAN

    def test_multi_subtask_order(self):
        c = _cortex()
        subtasks = c.decompose_goal("research the API\nimplement the client\nverify the build")
        assert len(subtasks) == 3
        assert [s.capability for s in subtasks] == [
            "research", "coding", "verification",
        ]
        assert [s.cell_kind for s in subtasks] == [
            CellKind.SCOUT, CellKind.ARTISAN, CellKind.QUALITY,
        ]

    def test_sequential_dependencies(self):
        c = _cortex()
        subtasks = c.decompose_goal("research it\nimplement it\ntest it")
        assert subtasks[0].depends_on == []
        assert subtasks[1].depends_on == [subtasks[0].id]
        assert subtasks[2].depends_on == [subtasks[1].id]

    def test_subtask_fields(self):
        c = _cortex()
        st = c.decompose_goal("implement a widget")[0]
        assert st.id.startswith("st_")
        assert st.status == "pending"
        assert st.result is None
        d = st.to_dict()
        assert d["cell_kind"] == "artisan"
        assert d["capability"] == "coding"

    def test_empty_goal(self):
        c = _cortex()
        assert c.decompose_goal("") == []


# ===========================================================================
# Child cell spawning
# ===========================================================================

class TestChildSpawning:
    def test_spawn_creates_active_child(self):
        c = _cortex()
        child = c.spawn_child(CellKind.ARTISAN, purpose="build")
        assert child.kind == "artisan"
        assert child.state is CellState.ACTIVE
        assert child.metadata["purpose"] == "build"
        assert child.metadata["spawned_by"] == c.id

    def test_spawn_registers_with_orchestrator(self):
        c = _cortex()
        child = c.spawn_child(CellKind.SCOUT)
        assert c.orchestrator.get_cell(child.id) is child

    def test_spawn_tracks_children(self):
        c = _cortex()
        c.spawn_child(CellKind.ARTISAN)
        c.spawn_child(CellKind.SCOUT)
        assert len(c.child_cells) == 2
        assert c._spawn_count == 2

    def test_spawn_not_available_before_colony(self):
        # Empty colony: routing a capability with no resident cell
        # should spawn an ephemeral child
        c = CortexCell(id="c1")
        res = c.route_task("coding", "write a function")
        assert res["success"] is True
        assert len(c.child_cells) == 1
        assert c.child_cells[next(iter(c.child_cells))].kind == "artisan"

    def test_spawn_prefers_resident_cell(self):
        c = _cortex(CellKind.ARTISAN)
        res = c.route_task("coding", "write a function")
        # Should use the resident artisan, not spawn
        assert res["success"] is True
        assert res["cell_id"] == "cell-artisan"
        assert len(c.child_cells) == 0

    def test_reap_all_children(self):
        c = _cortex()
        c.spawn_child(CellKind.ARTISAN)
        c.spawn_child(CellKind.SCOUT)
        reaped = c.reap_children()
        assert len(reaped) == 2
        assert c.child_cells == {}

    def test_reap_keeps_active(self):
        c = _cortex()
        c.spawn_child(CellKind.ARTISAN)
        reaped = c.reap_children(keep_active=True)
        assert reaped == []
        assert len(c.child_cells) == 1

    def test_custom_child_factory(self):
        orch, _ = _colony_with_kinds(CellKind.EXECUTOR)
        spawned = []

        def factory(kind: CellKind) -> BioCell:
            cell = BioCell(id=f"custom-{kind.value}", name="custom", kind=kind.value)
            spawned.append(cell)
            return cell

        c = CortexCell(id="c1", orchestrator=orch, child_factory=factory)
        child = c.spawn_child(CellKind.SCOUT)
        assert child.id == "custom-scout"
        assert len(spawned) == 1

    def test_spawn_multiple_distinct_ids(self):
        c = _cortex()
        a = c.spawn_child(CellKind.ARTISAN)
        b = c.spawn_child(CellKind.ARTISAN)
        assert a.id != b.id


# ===========================================================================
# Route task (Cortex plans, Orchestrator executes)
# ===========================================================================

class TestRouteTask:
    def test_route_by_capability(self):
        c = _cortex(CellKind.SCOUT, CellKind.ARTISAN)
        res = c.route_task("research", "find the docs")
        assert res["success"] is True
        assert res["cell_id"] == "cell-scout"

    def test_route_by_kind_string(self):
        c = _cortex(CellKind.ARTISAN)
        res = c.route_task("artisan", "write code")
        assert res["success"] is True
        assert res["cell_id"] == "cell-artisan"

    def test_route_unresolvable_kind(self):
        c = _cortex(CellKind.ARTISAN)
        res = c.route_task("nonexistent_cap_xyz", "do stuff")
        assert res["success"] is False
        assert "resolve" in res["error"].lower()

    def test_route_spawns_when_no_resident(self):
        c = _cortex(CellKind.EXECUTOR)  # no artisan in colony
        res = c.route_task("coding", "implement x")
        assert res["success"] is True
        assert len(c.child_cells) == 1

    def test_route_reports_to_immune(self):
        immune = ImmuneSystem()
        c = _cortex(CellKind.ARTISAN, immune=immune)
        c.route_task("coding", "write code")
        # Message recorded for the cortex
        assert not immune.is_quarantined(c.id)  # single msg, no anomaly

    def test_route_failure_reported_to_immune(self):
        immune = ImmuneSystem()
        c = _cortex(CellKind.ARTISAN, immune=immune)
        # Force a failure: route to a capability whose cell kind has no
        # active cell AND spawning is not possible (no such kind)
        res = c.route_task("nonexistent_cap", "x")
        assert res["success"] is False
        # Immune recorded the error message in stats
        assert c.id in immune._stats
        assert len(immune._stats[c.id].error_timestamps) >= 1


# ===========================================================================
# Workflow creation & state
# ===========================================================================

class TestWorkflow:
    def test_create_workflow_decomposes(self):
        c = _cortex(CellKind.SCOUT, CellKind.ARTISAN, CellKind.QUALITY)
        wf = c.create_workflow("research the api\nimplement it\nverify it")
        assert wf.state is WorkflowState.PLANNED
        assert wf.total == 3
        assert c.get_workflow(wf.id) is wf
        assert wf in c.list_workflows()

    def test_workflow_progress_empty(self):
        wf = Workflow(id="w1", goal="x")
        assert wf.progress == 0.0
        assert wf.total == 0
        assert wf.done == 0

    def test_workflow_progress_partial(self):
        wf = Workflow(id="w1", goal="x")
        s1 = SubTask(id="a", description="x", capability="coding", cell_kind=CellKind.ARTISAN)
        s2 = SubTask(id="b", description="y", capability="coding", cell_kind=CellKind.ARTISAN)
        s1.status = "done"
        wf.subtasks = [s1, s2]
        assert wf.progress == 0.5
        assert wf.done == 1
        assert wf.pending == 1

    def test_workflow_next_subtask_respects_deps(self):
        wf = Workflow(id="w1", goal="x")
        s1 = SubTask(id="a", description="x", capability="coding", cell_kind=CellKind.ARTISAN)
        s2 = SubTask(id="b", description="y", capability="coding", cell_kind=CellKind.ARTISAN)
        s2.depends_on.append("a")
        wf.subtasks = [s1, s2]
        assert wf.next_subtask() is s1
        s1.status = "done"
        assert wf.next_subtask() is s2

    def test_workflow_is_terminal(self):
        wf = Workflow(id="w1", goal="x")
        assert not wf.is_terminal()
        wf.state = WorkflowState.COMPLETED
        assert wf.is_terminal()
        wf.state = WorkflowState.RUNNING
        assert not wf.is_terminal()

    def test_workflow_to_dict(self):
        wf = Workflow(id="w1", goal="research and build")
        s = SubTask(id="a", description="r", capability="research", cell_kind=CellKind.SCOUT)
        wf.subtasks = [s]
        d = wf.to_dict()
        assert d["goal"] == "research and build"
        assert d["total"] == 1
        assert d["subtasks"][0]["cell_kind"] == "scout"

    def test_cancel_workflow(self):
        c = _cortex(CellKind.SCOUT, CellKind.ARTISAN)
        wf = c.create_workflow("research it\nimplement it")
        assert c.cancel_workflow(wf.id) is True
        assert wf.state is WorkflowState.CANCELLED
        assert all(s.status == "skipped" for s in wf.subtasks)

    def test_cancel_unknown_workflow(self):
        c = _cortex()
        assert c.cancel_workflow("nope") is False

    def test_cancel_terminal_workflow_noop(self):
        c = _cortex(CellKind.SCOUT, CellKind.ARTISAN)
        wf = c.create_workflow("research it")
        wf.state = WorkflowState.COMPLETED
        assert c.cancel_workflow(wf.id) is False
        assert wf.state is WorkflowState.COMPLETED

    def test_get_workflow_unknown(self):
        c = _cortex()
        assert c.get_workflow("ghost") is None


# ===========================================================================
# Workflow execution (cross-cell)
# ===========================================================================

class TestWorkflowExecution:
    def test_execute_all_subtasks_succeed(self):
        c = _cortex(CellKind.SCOUT, CellKind.ARTISAN, CellKind.QUALITY)
        wf = c.create_workflow("research the api\nimplement it\nverify it")
        res = c.execute_workflow(wf.id)
        assert res["success"] is True
        assert res["state"] == "completed"
        assert res["done"] == 3
        assert res["failed"] == 0
        assert res["progress"] == 1.0
        assert wf.state is WorkflowState.COMPLETED

    def test_execute_unknown_workflow(self):
        c = _cortex()
        res = c.execute_workflow("nope")
        assert res["success"] is False
        assert "Unknown workflow" in res["error"]

    def test_execute_terminal_workflow_noop(self):
        c = _cortex(CellKind.SCOUT)
        wf = c.create_workflow("research it")
        wf.state = WorkflowState.COMPLETED
        res = c.execute_workflow(wf.id)
        assert res["success"] is False
        assert "terminal" in res["error"].lower()

    def test_execute_spawns_children_for_missing_kinds(self):
        # Colony has only executor; workflow needs scout+artisan+quality
        c = _cortex(CellKind.EXECUTOR)
        wf = c.create_workflow("research it\nimplement it\nverify it")
        res = c.execute_workflow(wf.id)
        assert res["success"] is True
        assert res["done"] == 3
        # Children spawned for scout, artisan, quality
        assert len(c.child_cells) == 3

    def test_execute_failure_marks_downstream_skipped(self):
        # We force a failure by pointing a subtask at a capability that
        # has no matching cell kind AND no resident cell AND can't spawn
        # (because the kind is unknown). Simpler: use a workflow where
        # a mid subtask's capability has no cell kind.
        c = _cortex(CellKind.SCOUT, CellKind.ARTISAN, CellKind.QUALITY)
        wf = c.create_workflow("research it\nimplement it\nverify it")
        # Override the middle subtask to an unresolvable capability
        wf.subtasks[1].capability = "nonexistent_capability_zzz"
        res = c.execute_workflow(wf.id)
        assert res["success"] is False
        assert res["failed"] == 1
        # First subtask done, second failed, third skipped
        statuses = [s.status for s in wf.subtasks]
        assert statuses == ["done", "failed", "skipped"]
        assert wf.state is WorkflowState.FAILED

    def test_execute_results_stored(self):
        c = _cortex(CellKind.ARTISAN)
        wf = c.create_workflow("implement a widget")
        c.execute_workflow(wf.id)
        assert len(wf.results) == 1
        st = wf.subtasks[0]
        assert st.result is not None
        assert st.result["success"] is True

    def test_sequential_workflow_uses_real_cells(self):
        # All 4 production cells present; full pipeline runs on them
        c = _cortex(
            CellKind.SCOUT,
            CellKind.ARTISAN,
            CellKind.HIPPOCAMPUS,
            CellKind.QUALITY,
        )
        wf = c.create_workflow(
            "research the framework\nimplement the module\nremember the decision\nverify the build"
        )
        res = c.execute_workflow(wf.id)
        assert res["success"] is True
        assert res["done"] == 4
        # Verify each subtask hit the right resident cell
        expected_cells = ["cell-scout", "cell-artisan", "cell-hippocampus", "cell-quality"]
        for st, expected in zip(wf.subtasks, expected_cells):
            assert st.result is not None, f"{st.description} had no result"
            assert st.result["cell_id"] == expected, f"{st.capability} -> {st.result.get('cell_id')}"


# ===========================================================================
# Energy budget integration
# ===========================================================================

class TestEnergyIntegration:
    def test_registers_energy_consumer(self):
        budget = EnergyBudget(total_capacity=100.0)
        c = CortexCell(id="c1", energy_budget=budget, energy_priority=10)
        c.register_with_colony()
        assert c.id in budget.consumers
        assert budget.consumers[c.id].priority == 10

    def test_request_energy(self):
        budget = EnergyBudget(total_capacity=100.0)
        c = CortexCell(id="c1", energy_budget=budget)
        c.register_with_colony()
        assert c.request_energy(20.0, timestamp=1.0) is True
        assert budget.get_allocation("c1") == 20.0

    def test_release_energy(self):
        budget = EnergyBudget(total_capacity=100.0)
        c = CortexCell(id="c1", energy_budget=budget)
        c.register_with_colony()
        c.request_energy(20.0)
        c.release_energy(10.0)
        assert budget.get_allocation("c1") == 10.0

    def test_energy_pressure_no_budget(self):
        c = _cortex()
        assert c.energy_pressure() == 0.0

    def test_energy_pressure_with_budget(self):
        budget = EnergyBudget(total_capacity=100.0)
        c = CortexCell(id="c1", energy_budget=budget)
        c.register_with_colony()
        c.request_energy(50.0)
        assert c.energy_pressure() == 0.5

    def test_has_energy(self):
        budget = EnergyBudget(total_capacity=100.0)
        c = CortexCell(id="c1", energy_budget=budget)
        c.register_with_colony()
        assert c.has_energy(50.0) is True
        c.request_energy(80.0)
        assert c.has_energy(30.0) is False  # 80+30 > 100
        assert c.has_energy(19.0) is True   # 80+19 <= 100

    def test_no_budget_always_has_energy(self):
        c = _cortex()
        assert c.has_energy(9999) is True
        assert c.request_energy(5.0) is True


# ===========================================================================
# Immune system integration
# ===========================================================================

class TestImmuneIntegration:
    def test_report_anomaly_records(self):
        immune = ImmuneSystem()
        c = _cortex(immune=immune)
        c.report_anomaly("test anomaly")
        ledger = immune.query_ledger(c.id)
        assert len(ledger) >= 1

    def test_report_no_immune_noop(self):
        c = _cortex()
        c.report_anomaly("x")  # should not raise

    def test_is_quarantined_false_no_immune(self):
        c = _cortex()
        assert c.is_quarantined() is False

    def test_is_quarantined_false_with_immune(self):
        immune = ImmuneSystem()
        c = _cortex(immune=immune)
        assert c.is_quarantined() is False

    def test_quarantine_via_immune(self):
        immune = ImmuneSystem()
        c = _cortex(immune=immune)
        # Directly quarantine the cell
        immune.quarantine(c.id)
        assert c.is_quarantined() is True


# ===========================================================================
# Morphogenesis integration
# ===========================================================================

class TestMorphogenesisIntegration:
    def test_request_scaling_no_engine(self):
        c = _cortex()
        res = c.request_scaling(0.9)
        assert res["success"] is False
        assert "No morphogenesis" in res["error"]

    def test_request_scaling_with_engine(self):
        engine = MorphogenesisEngine(sustained_window_size=3)
        c = CortexCell(id="c1", morphogenesis=engine)
        res = c.request_scaling(0.9)
        assert res["success"] is True
        assert "action" in res
        assert "reason" in res

    def test_request_scaling_high_load_triggers_spawn(self):
        engine = MorphogenesisEngine(sustained_window_size=3, spawn_threshold=0.8)
        c = CortexCell(id="c1", morphogenesis=engine)
        # Feed 3 high-load samples
        for _ in range(3):
            res = c.request_scaling(0.95)
        # After 3 samples, the engine should decide SPAWN_CELL
        assert res is not None
        assert res["action"] == ReconfigAction.SPAWN_CELL.name

    def test_request_scaling_low_load_no_action(self):
        engine = MorphogenesisEngine(sustained_window_size=3, dormant_threshold=0.15)
        c = CortexCell(id="c1", morphogenesis=engine)
        res = None
        for _ in range(3):
            res = c.request_scaling(0.05)
        # Low sustained load -> DORMANT_CELL or NONE (no cells in engine state)
        assert res is not None
        assert res["success"] is True

    def test_spawn_updates_morphogenesis_load(self):
        engine = MorphogenesisEngine()
        c = CortexCell(id="c1", morphogenesis=engine)
        child = c.spawn_child(CellKind.ARTISAN)
        assert child.id in engine.organism_state.cells


# ===========================================================================
# Colony report / health / monitoring
# ===========================================================================

class TestColonyReport:
    def test_report_structure(self):
        c = _cortex(CellKind.ARTISAN)
        c.startup()
        report = c.colony_report()
        assert report["cell_id"] == c.id
        assert report["kind"] == "cortex"
        assert report["state"] == "active"
        assert report["total_workflows"] == 0
        assert report["children_spawned"] == 0
        assert "planning" in report["organelles"]
        assert "health" in report

    def test_report_after_workflow(self):
        c = _cortex(CellKind.ARTISAN)
        c.startup()
        wf = c.create_workflow("implement a widget")
        c.execute_workflow(wf.id)
        report = c.colony_report()
        assert report["total_workflows"] == 1
        assert report["workflows"][wf.id]["state"] == "completed"
        assert report["workflows"][wf.id]["progress"] == 1.0

    def test_report_with_children(self):
        c = _cortex()
        c.startup()
        c.spawn_child(CellKind.ARTISAN)
        report = c.colony_report()
        assert report["children_spawned"] == 1
        assert report["active_children"] == 1

    def test_report_with_quarantine(self):
        immune = ImmuneSystem()
        c = _cortex(immune=immune)
        c.startup()
        immune.quarantine(c.id)
        report = c.colony_report()
        assert report["quarantined"] is True

    def test_health_in_range(self):
        c = _cortex()
        c.startup()
        h = c.health()
        assert 0.0 <= h <= 100.0

    def test_health_deceased_zero(self):
        c = _cortex()
        c.startup()
        c.demise()
        assert c.health() == 0.0


# ===========================================================================
# Message routing
# ===========================================================================

class TestMessageRouting:
    def test_decompose_action(self):
        c = _cortex()
        c.startup()
        results = c.process_message({"action": "decompose", "goal": "research then build"})
        assert len(results) == 1
        assert results[0]["status"] == "decomposed"
        assert results[0]["count"] == 2

    def test_classify_action(self):
        c = _cortex()
        c.startup()
        results = c.process_message({"action": "classify", "goal": "write code"})
        assert results[0]["capability"] == "coding"
        assert results[0]["cell_kind"] == "artisan"

    def test_route_action(self):
        c = _cortex(CellKind.ARTISAN)
        c.startup()
        results = c.process_message(
            {"action": "route", "capability": "coding", "goal": "build x"}
        )
        assert results[0]["success"] is True

    def test_execute_workflow_action(self):
        c = _cortex(CellKind.ARTISAN)
        c.startup()
        wf = c.create_workflow("implement a widget")
        results = c.process_message({"action": "execute_workflow", "workflow_id": wf.id})
        assert results[0]["success"] is True
        assert results[0]["state"] == "completed"

    def test_report_action(self):
        c = _cortex()
        c.startup()
        results = c.process_message({"action": "report"})
        assert results[0]["cell_id"] == c.id

    def test_spawn_action(self):
        c = _cortex()
        c.startup()
        results = c.process_message({"action": "spawn", "kind": "scout"})
        assert results[0]["status"] == "spawned"
        assert results[0]["kind"] == "scout"

    def test_spawn_invalid_kind(self):
        c = _cortex()
        c.startup()
        results = c.process_message({"action": "spawn", "kind": "not-a-kind"})
        assert results[0]["status"] == "error"

    def test_deceased_cell_raises(self):
        c = _cortex()
        c.startup()
        c.demise()
        with pytest.raises(RuntimeError):
            c.process_message({"action": "report"})

    def test_unknown_action_delegates(self):
        c = _cortex()
        c.startup()
        # Unknown action falls through to BioCell.process_message
        results = c.process_message({"action": "mystery"})
        assert isinstance(results, list)


# ===========================================================================
# End-to-end: full colony orchestration
# ===========================================================================

class TestEndToEnd:
    def test_full_colony_lifecycle(self):
        """Full colony: all 4 production cells + executor. Cortex
        decomposes a multi-phase goal, routes each subtask to the right
        cell, and completes the workflow."""
        c = _cortex(
            CellKind.EXECUTOR,
            CellKind.SCOUT,
            CellKind.ARTISAN,
            CellKind.HIPPOCAMPUS,
            CellKind.QUALITY,
        )
        c.startup()

        # Decompose
        wf = c.create_workflow(
            "research the latest framework\n"
            "implement the integration module\n"
            "remember the architectural decision\n"
            "verify the tests pass"
        )
        assert wf.total == 4

        # Execute
        res = c.execute_workflow(wf.id)
        assert res["success"] is True
        assert res["done"] == 4
        assert res["failed"] == 0

        # All 4 subtasks routed to the correct resident cells
        routed_cells = [st.result["cell_id"] for st in wf.subtasks if st.result is not None]
        assert routed_cells == [
            "cell-scout",
            "cell-artisan",
            "cell-hippocampus",
            "cell-quality",
        ]

        # No children spawned (all kinds had resident cells)
        assert len(c.child_cells) == 0

        # Colony report reflects completion
        report = c.colony_report()
        assert report["total_workflows"] == 1
        assert report["workflows"][wf.id]["state"] == "completed"

    def test_colony_with_energy_and_immune(self):
        """Cortex with energy budget + immune system: runs a workflow
        while tracking energy and reporting to immune."""
        budget = EnergyBudget(total_capacity=100.0)
        immune = ImmuneSystem()
        c = CortexCell(
            id="c1",
            orchestrator=CellOrchestrator(registry=CellRegistry()),
            energy_budget=budget,
            immune=immune,
        )
        c.register_with_colony()

        # Allocate energy for the workflow
        assert c.request_energy(30.0) is True
        assert budget.get_allocation("c1") == 30.0

        # Run a workflow (spawns children since colony is empty)
        wf = c.create_workflow("implement a feature")
        res = c.execute_workflow(wf.id)
        assert res["success"] is True

        # Release energy after completion
        c.release_energy(30.0)
        assert budget.get_allocation("c1") == 0.0

        # Immune recorded messages in stats (not ledger - ledger only has anomalies)
        assert c.id in immune._stats
        assert len(immune._stats[c.id].msg_timestamps) >= 1
        # Successful workflow should not trigger quarantine
        assert not immune.is_quarantined(c.id)

    def test_orchestrator_route_task(self):
        """CellOrchestrator.route_task() routes by capability."""
        orch, cells = _full_colony()
        res = orch.route_task("coding", "write a function")
        assert res["success"] is True
        assert res["cell_id"] == "cell-artisan"

    def test_orchestrator_route_task_no_match(self):
        orch, _ = _full_colony()
        res = orch.route_task("nonexistent_capability", "x")
        assert res["success"] is False
        assert "No cell kind" in res["error"]

    def test_orchestrator_route_task_no_active_cell(self):
        registry = CellRegistry()
        orch = CellOrchestrator(registry=registry)
        # Register an inactive artisan
        registry.register(_make_cell("a1", CellKind.ARTISAN, active=False))
        res = orch.route_task("coding", "write code")
        assert res["success"] is False
        assert "No active cell" in res["error"]

    def test_cortex_and_orchestrator_collaboration(self):
        """The 'Cortex plans, Orchestrator executes' contract:
        Cortex decomposes, then calls orchestrator.route_task for each
        subtask."""
        orch, cells = _full_colony()
        c = CortexCell(id="c1", orchestrator=orch)
        c.startup()

        # Cortex decomposes
        subtasks = c.decompose_goal("research it then implement it then verify it")
        assert len(subtasks) == 3

        # Cortex routes each subtask through the orchestrator
        for st in subtasks:
            res = c.route_task(st.capability, st.description)
            assert res["success"] is True, f"Failed to route {st.capability}: {res}"

        # All 3 subtasks hit different resident cells
        routed_kinds: set[CellKind] = set()
        for st in subtasks:
            res = c.route_task(st.capability, st.description)
            assert res["success"] is True, f"Failed to route {st.capability}: {res}"
            cell = orch.get_cell(res["cell_id"])
            assert cell is not None, f"No cell {res['cell_id']}"
            routed_kinds.add(CellKind(cell.kind))
        assert CellKind.SCOUT in routed_kinds
        assert CellKind.ARTISAN in routed_kinds
        assert CellKind.QUALITY in routed_kinds
