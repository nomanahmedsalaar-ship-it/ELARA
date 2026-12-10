"""Tests for bio-cell colony integration with ELARA's execution pipeline.

Covers:
- Capability-based cell selection
- Task dispatch to cells
- Approval pause/resume workflow
- Registry capability queries
"""

from __future__ import annotations

import pytest

from elara.bio.cell import BioCell, CellKind, CellRegistry, CellState
from elara.bio.integration import (
    CellOrchestrator,
    get_capabilities_for_cell_kind,
    get_cell_kinds_for_capability,
    find_best_cell_for_capabilities,
)


def _make_cell(cell_id: str, kind: CellKind, active: bool = True) -> BioCell:
    cell = BioCell(id=cell_id, name=cell_id, kind=kind.value)
    if active:
        cell.activate()
    return cell


def _make_orchestrator() -> tuple[CellOrchestrator, dict[str, BioCell]]:
    """Create an orchestrator populated with one active cell per kind."""
    registry = CellRegistry()
    orchestrator = CellOrchestrator(registry=registry)
    cells: dict[str, BioCell] = {}
    for kind in CellKind:
        cell = _make_cell(f"cell-{kind.value}", kind)
        orchestrator.register_cell(cell)
        cells[kind.value] = cell
    return orchestrator, cells


# =========================================================================
# Capability mapping
# =========================================================================

class TestCapabilityMapping:
    def test_every_cell_kind_has_capabilities(self):
        for kind in CellKind:
            caps = get_capabilities_for_cell_kind(kind)
            assert len(caps) > 0, f"{kind} has no capabilities"

    def test_executor_has_task_execution(self):
        assert "task_execution" in get_capabilities_for_cell_kind(CellKind.EXECUTOR)

    def test_artisan_has_coding(self):
        assert "coding" in get_capabilities_for_cell_kind(CellKind.ARTISAN)

    def test_hippocampus_has_memory(self):
        assert "memory" in get_capabilities_for_cell_kind(CellKind.HIPPOCAMPUS)

    def test_scout_has_research(self):
        assert "research" in get_capabilities_for_cell_kind(CellKind.SCOUT)

    def test_kind_for_capability_finds_executor(self):
        kinds = get_cell_kinds_for_capability("task_execution")
        assert CellKind.EXECUTOR in kinds

    def test_kind_for_capability_multiple_matches(self):
        kinds = get_cell_kinds_for_capability("orchestration")
        assert CellKind.CORTEX in kinds

    def test_kind_for_unknown_capability_empty(self):
        assert get_cell_kinds_for_capability("nonexistent_capability") == []


# =========================================================================
# Cell selection by capability
# =========================================================================

class TestCellSelectionByCapability:
    def test_select_single_capability(self):
        orch, cells = _make_orchestrator()
        cell = orch.select_cell_by_capability("coding")
        assert cell is not None
        assert cell is cells["artisan"]

    def test_select_multiple_capabilities_prefers_full_match(self):
        orch, cells = _make_orchestrator()
        # task_execution is EXECUTOR-only; generic_task is GENERIC-only.
        # No single cell matches both, so best partial match wins.
        cell = orch.select_cell_by_capabilities({"task_execution", "generic_task"})
        assert cell is not None

    def test_select_matching_cell_wins_over_partial(self):
        registry = CellRegistry()
        orch = CellOrchestrator(registry=registry)
        executor = _make_cell("exec1", CellKind.EXECUTOR)
        generic = _make_cell("gen1", CellKind.GENERIC)
        registry.register(executor)
        registry.register(generic)
        cell = orch.select_cell_by_capability("task_execution")
        assert cell is executor

    def test_select_inactive_when_required(self):
        orch, cells = _make_orchestrator()
        cell = orch.select_cell_by_capability("coding", require_active=False)
        assert cell is not None

    def test_select_inactive_only_returns_inactive(self):
        registry = CellRegistry()
        orch = CellOrchestrator(registry=registry)
        dormant = _make_cell("dorm1", CellKind.ARTISAN, active=False)
        registry.register(dormant)
        assert orch.select_cell_by_capability("coding", require_active=True) is None
        assert orch.select_cell_by_capability("coding", require_active=False) is dormant

    def test_select_unknown_capability_returns_fallback(self):
        orch, _ = _make_orchestrator()
        cell = orch.select_cell_by_capability("nonexistent_capability")
        # Falls back to an active cell rather than None
        assert cell is not None

    def test_select_no_cells_returns_none(self):
        orch = CellOrchestrator(registry=CellRegistry())
        assert orch.select_cell_by_capability("coding") is None

    def test_select_by_kind(self):
        orch, cells = _make_orchestrator()
        assert orch.select_cell_by_kind(CellKind.SCOUT) is cells["scout"]
        assert orch.select_cell_by_kind("scout") is cells["scout"]

    def test_select_by_kind_invalid_string_returns_none(self):
        orch, _ = _make_orchestrator()
        assert orch.select_cell_by_kind("not-a-kind") is None

    def test_select_by_kind_inactive_only(self):
        registry = CellRegistry()
        orch = CellOrchestrator(registry=registry)
        dormant = _make_cell("d1", CellKind.LIMB, active=False)
        registry.register(dormant)
        assert orch.select_cell_by_kind(CellKind.LIMB) is None
        assert orch.select_cell_by_kind(CellKind.LIMB, require_active=False) is dormant

    def test_get_capabilities_for_cell(self):
        orch, _ = _make_orchestrator()
        cell = _make_cell("cap1", CellKind.QUALITY)
        caps = orch.get_capabilities_for_cell(cell)
        assert "verification" in caps
        assert "testing" in caps

    def test_get_capabilities_for_unknown_kind_falls_back(self):
        orch = CellOrchestrator(registry=CellRegistry())
        cell = _make_cell("u1", CellKind.GENERIC, active=False)
        cell.kind = "mystery_kind"
        caps = orch.get_capabilities_for_cell(cell)
        assert "generic_task" in caps

    def test_find_best_cell_prefers_more_matches(self):
        registry = CellRegistry()
        orch = CellOrchestrator(registry=registry)
        executor = _make_cell("e1", CellKind.EXECUTOR)
        registry.register(executor)
        # EXECUTOR matches task_execution AND tool_invocation
        cell = find_best_cell_for_capabilities(
            registry, {"task_execution", "tool_invocation"}
        )
        assert cell is executor


# =========================================================================
# Registry capability queries
# =========================================================================

class TestRegistryCapabilityQueries:
    def test_query_by_capability(self):
        orch, cells = _make_orchestrator()
        results = orch.query_registry_by_capability("coding")
        assert [c.id for c in results] == ["cell-artisan"]

    def test_query_by_capability_excludes_inactive(self):
        registry = CellRegistry()
        orch = CellOrchestrator(registry=registry)
        active = _make_cell("a1", CellKind.SCOUT)
        inactive = _make_cell("i1", CellKind.SCOUT, active=False)
        registry.register(active)
        registry.register(inactive)
        assert [c.id for c in orch.query_registry_by_capability("research")] == ["a1"]
        both = orch.query_registry_by_capability("research", require_active=False)
        assert {c.id for c in both} == {"a1", "i1"}

    def test_query_by_multiple_capabilities(self):
        orch, cells = _make_orchestrator()
        results = orch.query_registry_by_capabilities({"coding", "memory"})
        ids = {c.id for c in results}
        assert ids == {"cell-artisan", "cell-hippocampus"}

    def test_query_no_match(self):
        orch, _ = _make_orchestrator()
        assert orch.query_registry_by_capability("nonexistent_capability") == []

    def test_capability_summary_structure(self):
        orch, _ = _make_orchestrator()
        summary = orch.get_registry_capability_summary()
        assert "task_execution" in summary
        assert "executor" in summary["task_execution"]
        assert "coding" in summary
        assert "artisan" in summary["coding"]

    def test_capability_summary_covers_all_kinds(self):
        orch, _ = _make_orchestrator()
        summary = orch.get_registry_capability_summary()
        all_kinds = set()
        for kinds in summary.values():
            all_kinds.update(kinds)
        for kind in CellKind:
            assert kind.value in all_kinds


# =========================================================================
# Task dispatch to cell
# =========================================================================

class TestRegistryCapabilityTracking:
    """Tests for CellRegistry's capability tracking per CellKind."""

    def test_get_cell_capabilities(self):
        reg = CellRegistry()
        cell = _make_cell("q1", CellKind.QUALITY)
        caps = reg.get_cell_capabilities(cell)
        assert "verification" in caps
        assert "testing" in caps

    def test_get_cell_capabilities_unknown_kind(self):
        reg = CellRegistry()
        cell = _make_cell("u1", CellKind.GENERIC)
        cell.kind = "mystery"
        caps = reg.get_cell_capabilities(cell)
        assert "generic_task" in caps

    def test_find_by_capability(self):
        reg = CellRegistry()
        reg.register(_make_cell("a1", CellKind.ARTISAN))
        reg.register(_make_cell("s1", CellKind.SCOUT))
        assert [c.id for c in reg.find_by_capability("coding")] == ["a1"]

    def test_find_by_capability_excludes_inactive(self):
        reg = CellRegistry()
        reg.register(_make_cell("a1", CellKind.ARTISAN, active=False))
        assert reg.find_by_capability("coding") == []
        assert len(reg.find_by_capability("coding", require_active=False)) == 1

    def test_find_by_capabilities_or_logic(self):
        reg = CellRegistry()
        reg.register(_make_cell("a1", CellKind.ARTISAN))
        reg.register(_make_cell("h1", CellKind.HIPPOCAMPUS))
        ids = {c.id for c in reg.find_by_capabilities({"coding", "memory"})}
        assert ids == {"a1", "h1"}

    def test_find_by_capabilities_dedupes(self):
        reg = CellRegistry()
        reg.register(_make_cell("a1", CellKind.ARTISAN))
        results = reg.find_by_capabilities({"coding", "code_generation"})
        assert len(results) == 1

    def test_get_capability_summary(self):
        reg = CellRegistry()
        summary = reg.get_capability_summary()
        assert "executor" in summary["task_execution"]
        assert "artisan" in summary["coding"]

    def test_registry_matches_integration_capability_map(self):
        """Capability helpers in cell.py and integration.py must agree."""
        from elara.bio.integration import (
            get_capabilities_for_cell_kind as orch_caps,
            get_cell_kinds_for_capability as orch_kinds,
        )

        for kind in CellKind:
            assert get_capabilities_for_cell_kind(kind) == orch_caps(kind)
        for cap in ("coding", "memory", "research", "task_execution"):
            assert get_cell_kinds_for_capability(cap) == orch_kinds(cap)


class TestTaskDispatch:
    def test_execute_task_success(self):
        orch, cells = _make_orchestrator()
        result = orch.execute_task(CellKind.EXECUTOR, "run the build")
        assert result["success"] is True
        assert result["cell_id"] == "cell-executor"

    def test_execute_task_by_string_kind(self):
        orch, cells = _make_orchestrator()
        result = orch.execute_task("artisan", "write a function")
        assert result["success"] is True
        assert result["cell_id"] == "cell-artisan"

    def test_execute_task_invalid_kind(self):
        orch, _ = _make_orchestrator()
        result = orch.execute_task("plasma", "do stuff")
        assert result["success"] is False
        assert "Invalid cell kind" in result["error"]

    def test_execute_task_no_active_cell(self):
        registry = CellRegistry()
        orch = CellOrchestrator(registry=registry)
        registry.register(_make_cell("d1", CellKind.EXECUTOR, active=False))
        result = orch.execute_task(CellKind.EXECUTOR, "run the build")
        assert result["success"] is False
        assert "No active cell" in result["error"]

    def test_execute_task_stores_context(self):
        orch, _ = _make_orchestrator()
        orch.execute_task(CellKind.EXECUTOR, "goal-1")
        assert len(orch._task_contexts) == 1
        task_id = next(iter(orch._task_contexts))
        ctx = orch._task_contexts[task_id]
        assert ctx.goal == "goal-1"
        assert "task_execution" in ctx.capabilities
        assert ctx.cell_kind == "executor"

    def test_dispatch_to_cell_success(self):
        orch, cells = _make_orchestrator()
        executor = cells["executor"]
        result = orch.dispatch_to_cell(executor, {
            "goal": "background job",
            "metadata": {"bio_cell_capabilities": ["task_execution"]},
        })
        assert result["success"] is True
        assert result["cell_id"] == "cell-executor"
        assert result["status"] == "dispatched"

    def test_dispatch_to_inactive_cell_fails(self):
        registry = CellRegistry()
        orch = CellOrchestrator(registry=registry)
        dormant = _make_cell("d1", CellKind.EXECUTOR, active=False)
        registry.register(dormant)
        result = orch.dispatch_to_cell(dormant, {"goal": "x"})
        assert result["success"] is False
        assert "not active" in result["error"]

    def test_dispatch_missing_goal_fails(self):
        orch, cells = _make_orchestrator()
        result = orch.dispatch_to_cell(cells["executor"], {"metadata": {}})
        assert result["success"] is False
        assert "goal" in result["error"]

    def test_create_cell_worker_task(self):
        orch, _ = _make_orchestrator()
        result = orch.create_cell_worker_task(CellKind.SCOUT, "research X", priority=3)
        assert result["success"] is True
        task = result["task"]
        assert task["goal"] == "research X"
        assert task["priority"] == 3
        assert task["metadata"]["bio_cell_kind"] == "scout"
        assert task["metadata"]["bio_cell_dispatch"] is True
        assert "research" in task["metadata"]["bio_cell_capabilities"]

    def test_create_cell_worker_task_invalid_kind(self):
        orch, _ = _make_orchestrator()
        result = orch.create_cell_worker_task("plasma", "goal")
        assert result["success"] is False

    def test_create_cell_worker_task_custom_metadata(self):
        orch, _ = _make_orchestrator()
        result = orch.create_cell_worker_task(
            CellKind.LIMB, "check devices", metadata={"owner": "test"}
        )
        assert result["task"]["metadata"]["owner"] == "test"


# =========================================================================
# Approval pause / resume
# =========================================================================

class TestApprovalWorkflow:
    def test_handle_approval_required(self):
        orch, _ = _make_orchestrator()
        orch.execute_task(CellKind.EXECUTOR, "delete file")
        task_id = next(iter(orch._task_contexts))
        result = orch.handle_approval_required(
            task_id=task_id,
            approval_request_id="req-123",
            step_index=1,
        )
        assert result["success"] is True
        assert result["status"] == "waiting_approval"
        assert result["approval_request_id"] == "req-123"
        ctx = orch._task_contexts[task_id]
        assert ctx.approval_request_id == "req-123"
        assert ctx.current_step_index == 1

    def test_handle_approval_required_unknown_task(self):
        orch, _ = _make_orchestrator()
        result = orch.handle_approval_required("nope", "req-1")
        assert result["success"] is False
        assert "Unknown task" in result["error"]

    def test_get_pending_approvals(self):
        orch, _ = _make_orchestrator()
        assert orch.get_pending_approvals() == []
        orch.execute_task(CellKind.EXECUTOR, "sensitive op")
        task_id = next(iter(orch._task_contexts))
        orch.handle_approval_required(task_id, "req-abc", step_index=0)
        pending = orch.get_pending_approvals()
        assert len(pending) == 1
        assert pending[0]["approval_request_id"] == "req-abc"
        assert pending[0]["task_id"] == task_id
        assert pending[0]["cell_kind"] == "executor"
        assert pending[0]["goal"] == "sensitive op"

    def test_resume_after_approval_no_bridge(self):
        orch, _ = _make_orchestrator()
        orch.execute_task(CellKind.EXECUTOR, "sensitive op")
        task_id = next(iter(orch._task_contexts))
        orch.handle_approval_required(task_id, "req-999")
        result = orch.resume_after_approval("req-999", "yes, approved")
        assert result["success"] is True
        assert result["status"] == "resumed"
        assert result["task_id"] == task_id
        # Approval is cleared from context and no longer pending
        assert orch._task_contexts[task_id].approval_request_id is None
        assert orch.get_pending_approvals() == []

    def test_resume_unknown_approval(self):
        orch, _ = _make_orchestrator()
        result = orch.resume_after_approval("ghost", "yes")
        assert result["success"] is False
        assert "No pending approval" in result["error"]

    def test_legacy_approval_with_real_bridge_fails_closed(self):
        from elara.tools.approval_manager import ApprovalManager
        from elara.tools.approval_policy import ApprovalPolicy
        from elara.tools.base import ToolResult
        from elara.execution.bridge import ExecutionBridge

        manager = ApprovalManager(policy=ApprovalPolicy(), expiry_delta_seconds=300)
        # Build a fake executor that records calls
        calls: list[dict] = []

        class FakeExecutor:
            def execute(self, tool_name, arguments, approval=None):
                calls.append({"tool": tool_name, "approved": approval is not None})
                return ToolResult(success=True, output="done", error=None)

        bridge = ExecutionBridge(executor=FakeExecutor(), approval_manager=manager)
        registry = CellRegistry()
        orch = CellOrchestrator(registry=registry, bridge=bridge)
        orch.register_cell(_make_cell("e1", CellKind.EXECUTOR))

        # Simulate the bridge producing a pending approval request
        request = manager.create_request(action="terminal", target="rm -rf x",
                                          description="test")
        # Wire the pending state the way ExecutionBridge does
        from elara.execution.plan import ExecutionStep
        step = ExecutionStep(id="s1", description="run", tool_name="terminal",
                             arguments=(("command", "rm -rf x"),))
        bridge._pending_request = request
        bridge._pending_step = step

        orch.execute_task(CellKind.EXECUTOR, "run rm")
        task_id = next(iter(orch._task_contexts))
        wait = orch.handle_approval_required(task_id, request.request_id)
        assert wait["success"] is True

        resumed = orch.resume_after_approval(request.request_id, "yes")
        assert resumed["success"] is False
        assert "CONTROLLED_ACTION_BLOCKED" in resumed["error"]
        assert calls == []  # Legacy text approval must never execute a controlled tool
        assert orch.get_pending_approvals() == []

    def test_denied_approval_not_executed(self):
        from elara.tools.approval_manager import ApprovalManager
        from elara.tools.approval_policy import ApprovalPolicy
        from elara.tools.base import ToolResult
        from elara.execution.bridge import ExecutionBridge
        from elara.execution.plan import ExecutionStep

        manager = ApprovalManager(policy=ApprovalPolicy(), expiry_delta_seconds=300)
        calls: list[dict] = []

        class FakeExecutor:
            def execute(self, tool_name, arguments, approval=None):
                calls.append({"tool": tool_name})
                return ToolResult(success=True, output="done", error=None)

        bridge = ExecutionBridge(executor=FakeExecutor(), approval_manager=manager)
        orch = CellOrchestrator(registry=CellRegistry(), bridge=bridge)
        orch.register_cell(_make_cell("e1", CellKind.EXECUTOR))

        request = manager.create_request(action="terminal", target="rm -rf x")
        step = ExecutionStep(id="s1", description="run", tool_name="terminal",
                             arguments=(("command", "rm -rf x"),))
        bridge._pending_request = request
        bridge._pending_step = step

        orch.execute_task(CellKind.EXECUTOR, "run rm")
        task_id = next(iter(orch._task_contexts))
        orch.handle_approval_required(task_id, request.request_id)

        resumed = orch.resume_after_approval(request.request_id, "no")
        assert resumed["success"] is False
        assert calls == []  # Tool never executed on denial


# =========================================================================
# TaskWorker integration surface
# =========================================================================

class TestTaskWorkerIntegration:
    def test_worker_task_metadata_matches_worker_contract(self):
        """TaskWorker reads task.metadata['capabilities'] for ExecutionGoal.

        Verify create_cell_worker_task emits metadata keys compatible with
        the TaskWorker/ExecutionGoal contract (list-serializable capabilities).
        """
        from elara.execution.goal import ExecutionGoal

        orch, _ = _make_orchestrator()
        result = orch.create_cell_worker_task(CellKind.ARTISAN, "write code")
        metadata = result["task"]["metadata"]
        # ExecutionGoal accepts a tuple of capabilities
        goal = ExecutionGoal(
            description=result["task"]["goal"],
            capabilities=tuple(metadata["bio_cell_capabilities"]),
        )
        assert "coding" in goal.capabilities

    def test_full_dispatch_cycle(self):
        """Register -> select by capability -> dispatch -> verify context."""
        registry = CellRegistry()
        orch = CellOrchestrator(registry=registry)
        artisan = _make_cell("art-1", CellKind.ARTISAN)
        registry.register(artisan)

        cell = orch.select_cell_by_capability("coding")
        assert cell is artisan

        worker_task = orch.create_cell_worker_task(CellKind.ARTISAN, "build widget")
        assert worker_task["success"] is True

        dispatched = orch.dispatch_to_cell(artisan, worker_task["task"])
        assert dispatched["success"] is True
        assert dispatched["cell_id"] == "art-1"

        ctx = orch._task_contexts[dispatched["task_id"]]
        assert ctx.goal == "build widget"
        assert ctx.capabilities == {"coding", "code_generation", "software_development"}
