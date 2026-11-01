"""Tests for Phase 12 — Motor consent-gated action execution cell (bio/motor.py).

Covers:
- ActionRecord audit dataclass
- ActionOrganelle (tool classification, execution via real ToolExecutor,
  no-executor fallback, history, invocation counts)
- ConsentOrganelle (inline consent, real ApprovalManager path,
  history limits)
- MotorCell (construction, lifecycle, execute_tool consent gating for
  read-only / controlled-write / restricted tools, immune reporting,
  comm bus broadcasts, energy, process_message routing, colony report)
- register_motor_with_orchestrator (capability routing through
  CellOrchestrator, route_task / select_cell_by_kind /
  query_registry_by_capability)
- End-to-end: read-only tool runs without consent, write tool blocks
  without consent, write tool runs with auto_consent, restricted tool
  requires consent.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from elara.bio.cell import CellKind, CellRegistry, CellState
from elara.bio.energy import EnergyBudget
from elara.bio.immune import ImmuneSystem
from elara.bio.integration import CellOrchestrator
from elara.bio.motor import (
    ActionOrganelle,
    ActionRecord,
    ConsentOrganelle,
    MotorCell,
    MotorNucleusOrganelle,
    register_motor_with_orchestrator,
)
from elara.tools import CalculatorTool, FileReadTool, FileWriteTool, ToolExecutor, ToolRegistry
from elara.tools.approval import ToolApproval
from elara.tools.approval_manager import ApprovalDecision, ApprovalManager
from elara.tools.safety_policy import ToolSafetyPolicy


# ===========================================================================
# Helpers
# ===========================================================================


def make_calculator_executor() -> ToolExecutor:
    """Real ToolExecutor with a real CalculatorTool (read-only)."""
    registry = ToolRegistry()
    registry.register(CalculatorTool())
    return ToolExecutor(registry)


def make_file_executor(tmp_path: Path) -> ToolExecutor:
    """Real ToolExecutor with file read/write tools rooted at tmp_path."""
    registry = ToolRegistry()
    registry.register(FileReadTool(tmp_path))
    registry.register(FileWriteTool(tmp_path))
    return ToolExecutor(registry)


class _FakeExecutor:
    """Minimal executor double for tests that need custom behaviour."""

    def __init__(self, registry: ToolRegistry, results: dict[str, Any] | None = None):
        self.registry = registry
        self.safety_policy = ToolSafetyPolicy()
        self._results = results or {}
        self.calls: list[tuple[str, dict, Any]] = []

    def execute(self, tool_name, arguments=None, approval=None):
        from elara.tools.base import ToolResult

        self.calls.append((tool_name, arguments or {}, approval))
        if tool_name in self._results:
            return self._results[tool_name]
        return ToolResult(success=True, output=f"ok:{tool_name}")


def _make_cell(executor=None, approval_manager=None, **kwargs) -> MotorCell:
    cell = MotorCell(
        cell_id=kwargs.pop("cell_id", "motor-test"),
        executor=executor,
        approval_manager=approval_manager,
        **kwargs,
    )
    cell.activate()
    return cell


# ===========================================================================
# ActionRecord
# ===========================================================================


class TestActionRecord:
    def test_record_fields(self):
        rec = ActionRecord(
            action_id="a1",
            tool_name="calculator",
            arguments={"expression": "1+1"},
            approval_decision=None,
            consented=True,
            result_success=True,
            result_output="2",
            result_error=None,
            duration_ms=3,
            energy_cost=0.1,
            timestamp=1234.5,
        )
        assert rec.action_id == "a1"
        assert rec.tool_name == "calculator"
        assert rec.arguments == {"expression": "1+1"}
        assert rec.consented is True
        assert rec.result_success is True
        assert rec.result_output == "2"
        assert rec.result_error is None
        assert rec.duration_ms == 3
        assert rec.energy_cost == 0.1
        assert rec.timestamp == 1234.5

    def test_record_with_decision(self):
        rec = ActionRecord(
            action_id="a2",
            tool_name="file_write",
            arguments={"path": "x.txt"},
            approval_decision={"request_id": "r1", "execution_decision": True},
            consented=True,
            result_success=True,
            result_output="",
            result_error=None,
            duration_ms=1,
            energy_cost=0.3,
            timestamp=0.0,
        )
        assert rec.approval_decision is not None
        assert rec.approval_decision["request_id"] == "r1"
        assert rec.approval_decision["execution_decision"] is True


# ===========================================================================
# ActionOrganelle — classification
# ===========================================================================


class TestActionOrganelleClassification:
    def _org(self, executor) -> ActionOrganelle:
        org = ActionOrganelle(id="test_org")
        org.set_executor(executor)
        return org

    def test_classify_read_only(self, tmp_path):
        org = self._org(make_file_executor(tmp_path))
        assert org.classify_tool("file_read") == "read_only"

    def test_classify_controlled_write(self, tmp_path):
        org = self._org(make_file_executor(tmp_path))
        assert org.classify_tool("file_write") == "controlled_write"

    def test_classify_restricted(self):
        from elara.tools.terminal import TerminalTool

        registry = ToolRegistry()
        registry.register(TerminalTool())
        org = self._org(ToolExecutor(registry))
        assert org.classify_tool("terminal") == "restricted"

    def test_classify_unknown_tool(self, tmp_path):
        org = self._org(make_file_executor(tmp_path))
        assert org.classify_tool("nonexistent_tool") == "unknown"

    def test_classify_without_executor(self):
        org = ActionOrganelle(id="bare_org")
        assert org.classify_tool("file_read") == "unknown"

    def test_available_tools(self, tmp_path):
        org = self._org(make_file_executor(tmp_path))
        tools = org.get_available_tools()
        assert "file_read" in tools
        assert "file_write" in tools

    def test_available_tools_without_executor(self):
        org = ActionOrganelle(id="bare_org2")
        assert org.get_available_tools() == []


# ===========================================================================
# ActionOrganelle — execution
# ===========================================================================


class TestActionOrganelleExecution:
    def test_execute_read_only_tool_succeeds(self, tmp_path):
        org = ActionOrganelle(id="org_ro")
        org.set_executor(make_calculator_executor())
        rec = org.execute("calculator", {"expression": "20 + 22"})
        assert rec.result_success is True
        assert rec.result_output == "42"
        assert rec.result_error is None
        assert rec.consented is True
        assert rec.tool_name == "calculator"
        assert rec.energy_cost == 0.1

    def test_execute_unknown_tool_fails(self, tmp_path):
        org = ActionOrganelle(id="org_unk")
        org.set_executor(make_calculator_executor())
        rec = org.execute("does_not_exist", {})
        assert rec.result_success is False
        assert rec.result_error is not None
        assert "Unknown tool" in rec.result_error

    def test_execute_with_executor_failure(self, tmp_path):
        executor = _FakeExecutor(
            ToolRegistry(),
            results={"broken": None},  # replaced below
        )
        from elara.tools.base import Tool, ToolResult

        class BrokenTool(Tool):
            name = "broken"
            description = "Fails"

            def execute(self, **kw):
                raise RuntimeError("boom")

        registry = ToolRegistry()
        registry.register(BrokenTool())
        exec2 = ToolExecutor(registry)
        org = ActionOrganelle(id="org_brk")
        org.set_executor(exec2)
        rec = org.execute("broken")
        assert rec.result_success is False
        assert rec.result_error is not None
        assert "boom" in rec.result_error

    def test_execute_without_executor(self):
        org = ActionOrganelle(id="org_no_exec")
        rec = org.execute("calculator", {"expression": "1+1"})
        assert rec.result_success is False
        assert rec.result_error == "No tool executor configured"
        assert rec.duration_ms >= 0

    def test_write_tool_energy_cost_higher(self, tmp_path):
        registry = ToolRegistry()
        registry.register(FileWriteTool(tmp_path))
        org = ActionOrganelle(id="org_energy")
        org.set_executor(ToolExecutor(registry))

        from elara.tools.base import ToolResult

        # Bypass executor: inject fake results for file_write
        fake = _FakeExecutor(
            registry,
            results={"file_write": ToolResult(success=True, output="written")},
        )
        org.set_executor(fake)
        rec = org.execute("file_write", {"path": "a.txt", "content": "hi"})
        assert rec.energy_cost == 0.3

    def test_history_tracks_records(self, tmp_path):
        org = ActionOrganelle(id="org_hist")
        org.set_executor(make_calculator_executor())
        org.execute("calculator", {"expression": "1+1"})
        org.execute("calculator", {"expression": "2+2"})
        hist = org.get_history()
        assert len(hist) == 2
        assert all(h["tool_name"] == "calculator" for h in hist)
        assert all(h["success"] for h in hist)

    def test_history_filter_by_tool(self, tmp_path):
        org = ActionOrganelle(id="org_hist2")
        org.set_executor(make_calculator_executor())
        org.execute("calculator", {"expression": "1+1"})
        assert org.get_history(tool_name="other") == []
        assert len(org.get_history(tool_name="calculator")) == 1

    def test_history_limit(self, tmp_path):
        org = ActionOrganelle(id="org_hist3")
        org.set_executor(make_calculator_executor())
        for i in range(10):
            org.execute("calculator", {"expression": "1+1"})
        assert len(org.get_history(limit=3)) == 3

    def test_invocation_counts(self, tmp_path):
        org = ActionOrganelle(id="org_cnt")
        org.set_executor(make_calculator_executor())
        org.execute("calculator", {"expression": "1+1"})
        org.execute("calculator", {"expression": "2+2"})
        org.execute("does_not_exist")
        assert org._invocation_counts.get("calculator") == 2
        assert org._invocation_counts.get("does_not_exist") == 1

    def test_history_eviction(self, tmp_path):
        org = ActionOrganelle(id="org_evict", max_history=5)
        org.set_executor(make_calculator_executor())
        for i in range(10):
            org.execute("calculator", {"expression": "1+1"})
        assert len(org._records) == 5

    def test_approval_decision_metadata_captured(self, tmp_path):
        org = ActionOrganelle(id="org_dec")
        org.set_executor(make_calculator_executor())
        decision = ApprovalDecision(
            request_id="req_1",
            action="file_write",
            target="a.txt",
            user_response="yes",
            extracted_token="yes",
            token_is_explicit_approval=True,
            token_is_conditional=False,
            token_is_uncertain=False,
            token_is_ambiguous=False,
            policy_result="APPROVED",
            timestamp="2026-01-01T00:00:00Z",
            expiry_status="active",
            consumed_status="not_consumed",
            execution_decision=True,
            reason="User approved",
        )
        approval = ToolApproval(
            tool_name="calculator",
            approved=True,
            approval_decision=decision,
        )
        rec = org.execute("calculator", {"expression": "1+1"}, approval=approval)
        assert rec.approval_decision is not None
        assert rec.approval_decision["request_id"] == "req_1"
        assert rec.approval_decision["execution_decision"] is True
        assert rec.consented is True

    def test_process_execute_action(self, tmp_path):
        org = ActionOrganelle(id="org_proc")
        org.set_executor(make_calculator_executor())
        result = org.process({
            "action": "execute",
            "tool_name": "calculator",
            "arguments": {"expression": "5 * 6"},
        })
        assert result["status"] == "ok"
        assert result["output"] == "30"

    def test_process_classify_action(self, tmp_path):
        org = ActionOrganelle(id="org_proc2")
        org.set_executor(make_file_executor(tmp_path))
        result = org.process({"action": "classify", "tool_name": "file_read"})
        assert result["class"] == "read_only"

    def test_process_available_tools_action(self, tmp_path):
        org = ActionOrganelle(id="org_proc3")
        org.set_executor(make_file_executor(tmp_path))
        result = org.process({"action": "available_tools"})
        assert "file_read" in result["tools"]

    def test_process_history_action(self, tmp_path):
        org = ActionOrganelle(id="org_proc4")
        org.set_executor(make_calculator_executor())
        org.execute("calculator", {"expression": "1+1"})
        result = org.process({"action": "history"})
        assert len(result["records"]) == 1

    def test_process_invocation_counts_action(self, tmp_path):
        org = ActionOrganelle(id="org_proc5")
        org.set_executor(make_calculator_executor())
        org.execute("calculator", {"expression": "1+1"})
        result = org.process({"action": "invocation_counts"})
        assert result["counts"]["calculator"] == 1

    def test_process_unknown_action(self, tmp_path):
        org = ActionOrganelle(id="org_proc6")
        result = org.process({"action": "nonsense"})
        assert result["status"] == "unknown_action"


# ===========================================================================
# ConsentOrganelle
# ===========================================================================


class TestConsentOrganelle:
    def test_inline_consent_granted(self):
        org = ConsentOrganelle(id="consent1")
        decision = org.request_consent(
            tool_name="file_write", target="a.txt", user_response="yes"
        )
        assert decision["granted"] is True
        assert decision["tool_name"] == "file_write"
        assert decision["target"] == "a.txt"
        assert decision["user_response"] == "yes"

    def test_inline_consent_rejected(self):
        org = ConsentOrganelle(id="consent2")
        decision = org.request_consent(
            tool_name="file_write", target="a.txt", user_response="no"
        )
        assert decision["granted"] is False

    def test_inline_consent_variants(self):
        org = ConsentOrganelle(id="consent3")
        for response in ("approved", "allow", "go", "YES", "Approved"):
            d = org.request_consent("file_write", "t", response)
            assert d["granted"] is True, f"{response} should grant"

    def test_inline_consent_pending_without_response(self):
        org = ConsentOrganelle(id="consent4")
        d = org.request_consent("file_write", "t")
        assert d["granted"] is False
        # Without a manager, the inline path just sets granted=False
        # pending key only exists with real ApprovalManager
        assert "pending" not in d or d["pending"] is True

    def test_consent_history(self):
        org = ConsentOrganelle(id="consent5")
        org.request_consent("file_write", "a", "yes")
        org.request_consent("file_write", "b", "no")
        hist = org.get_consent_history()
        assert len(hist) == 2
        assert hist[0]["target"] == "a"
        assert hist[1]["target"] == "b"

    def test_consent_history_limit(self):
        org = ConsentOrganelle(id="consent6", max_decisions=3)
        for i in range(6):
            org.request_consent("file_write", f"t{i}", "yes")
        assert len(org.get_consent_history()) == 3

    def test_status_action(self):
        org = ConsentOrganelle(id="consent7")
        result = org.process({"action": "status"})
        assert result["has_manager"] is False
        assert result["decisions_count"] == 0

    def test_request_consent_action(self):
        org = ConsentOrganelle(id="consent8")
        result = org.process({
            "action": "request_consent",
            "tool_name": "file_write",
            "target": "x.txt",
            "user_response": "yes",
        })
        assert result["status"] == "ok"
        assert result["decision"]["granted"] is True

    def test_consent_history_action(self):
        org = ConsentOrganelle(id="consent9")
        org.request_consent("file_write", "t", "yes")
        result = org.process({"action": "consent_history"})
        assert len(result["decisions"]) == 1

    def test_unknown_action(self):
        org = ConsentOrganelle(id="consent10")
        result = org.process({"action": "bogus"})
        assert result["status"] == "unknown_action"

    def test_real_approval_manager_integration(self):
        manager = ApprovalManager()
        org = ConsentOrganelle(id="consent_am")
        org.set_approval_manager(manager)
        result = org.process({"action": "status"})
        assert result["has_manager"] is True
        assert result["decisions_count"] == 0


# ===========================================================================
# MotorCell — construction and lifecycle
# ===========================================================================


class TestMotorCellBasics:
    def test_default_kind_is_limb(self):
        cell = MotorCell(cell_id="m1")
        assert cell.kind == "limb"
        assert cell.kind == CellKind.LIMB.value

    def test_state_starts_birth(self):
        cell = MotorCell(cell_id="m2")
        assert cell.state is CellState.BIRTH

    def test_auto_cell_id(self):
        cell = MotorCell()
        assert cell.id.startswith("motor_")
        assert len(cell.id) > 6

    def test_organelles_present(self):
        cell = MotorCell(cell_id="m3")
        kinds = {o.kind for o in cell.list_organelles()}
        assert {"nucleus", "action", "consent", "communication"} <= kinds

    def test_properties(self):
        cell = MotorCell(cell_id="m4")
        assert isinstance(cell.action, ActionOrganelle)
        assert isinstance(cell.consent, ConsentOrganelle)
        assert isinstance(cell.nucleus, MotorNucleusOrganelle)

    def test_nucleus_identity(self):
        cell = MotorCell(cell_id="m5", name="my-motor")
        result = cell.nucleus.process({"action": "identity"})
        assert result["cell_id"] == "m5"
        assert result["cell_name"] == "my-motor"
        assert result["kind"] == "limb"

    def test_deceased_cell_blocks_execution(self):
        cell = _make_cell()
        cell.demise()
        with pytest.raises(RuntimeError):
            cell.execute_tool("calculator", {"expression": "1+1"})

    def test_deceased_cell_blocks_messages(self):
        cell = _make_cell()
        cell.demise()
        with pytest.raises(RuntimeError):
            cell.process_message({"action": "identity"})


# ===========================================================================
# MotorCell — execute_tool consent gating
# ===========================================================================


class TestMotorCellExecuteTool:
    def test_read_only_runs_without_consent(self, tmp_path):
        cell = _make_cell(executor=make_calculator_executor())
        rec = cell.execute_tool("calculator", {"expression": "10 + 5"})
        assert rec.result_success is True
        assert rec.result_output == "15"
        assert rec.consented is True
        # Read-only: no consent decision created
        assert cell.consent.get_consent_history() == []

    def test_read_only_bypasses_consent_even_with_manager(self, tmp_path):
        manager = ApprovalManager()
        cell = _make_cell(
            executor=make_calculator_executor(), approval_manager=manager
        )
        rec = cell.execute_tool("calculator", {"expression": "2*2"})
        assert rec.result_success is True
        assert rec.result_output == "4"
        assert cell.consent.get_consent_history() == []

    def test_write_tool_blocked_without_consent(self, tmp_path):
        cell = _make_cell(executor=make_file_executor(tmp_path))
        rec = cell.execute_tool(
            "file_write", {"path": "a.txt", "content": "hi"}
        )
        assert rec.result_success is False
        assert rec.consented is False
        assert "Consent not granted" in (rec.result_error or "")
        # A pending consent request was recorded
        hist = cell.consent.get_consent_history()
        assert len(hist) == 1
        assert hist[0]["granted"] is False

    def test_write_tool_blocked_on_rejection(self, tmp_path):
        cell = _make_cell(executor=make_file_executor(tmp_path))
        rec = cell.execute_tool(
            "file_write",
            {"path": "a.txt", "content": "hi"},
            user_response="no",
        )
        assert rec.result_success is False
        assert rec.consented is False
        hist = cell.consent.get_consent_history()
        assert hist[0]["granted"] is False
        assert hist[0]["user_response"] == "no"

    def test_write_tool_runs_with_auto_consent(self, tmp_path):
        # Use a fake executor so file_write actually "succeeds" deterministically
        from elara.tools.base import ToolResult

        registry = ToolRegistry()
        registry.register(FileWriteTool(tmp_path))
        executor = _FakeExecutor(
            registry, results={"file_write": ToolResult(success=True, output="written")}
        )
        cell = _make_cell(executor=executor)
        rec = cell.execute_tool(
            "file_write",
            {"path": "a.txt", "content": "hi"},
            auto_consent=True,
        )
        assert rec.result_success is True
        assert rec.consented is True
        assert rec.approval_decision is not None
        assert rec.approval_decision["granted"] is True

    def test_write_tool_runs_with_explicit_user_approval(self, tmp_path):
        from elara.tools.base import ToolResult

        registry = ToolRegistry()
        registry.register(FileWriteTool(tmp_path))
        executor = _FakeExecutor(
            registry, results={"file_write": ToolResult(success=True, output="ok")}
        )
        cell = _make_cell(executor=executor)
        rec = cell.execute_tool(
            "file_write",
            {"path": "b.txt", "content": "x"},
            user_response="approved",
        )
        assert rec.consented is True
        hist = cell.consent.get_consent_history()
        assert hist[0]["granted"] is True

    def test_restricted_tool_requires_consent(self, tmp_path):
        from elara.tools.terminal import TerminalTool
        from elara.tools.base import ToolResult

        registry = ToolRegistry()
        registry.register(TerminalTool())
        executor = ToolExecutor(registry)
        cell = _make_cell(executor=executor)
        # terminal is restricted — blocked without consent
        rec = cell.execute_tool("terminal", {"command": "echo hi"})
        assert rec.result_success is False
        assert "Consent not granted" in (rec.result_error or "")
        assert rec.consented is False

    def test_restricted_tool_with_auto_consent_reaches_executor(self, tmp_path):
        from elara.tools.terminal import TerminalTool

        registry = ToolRegistry()
        registry.register(TerminalTool())
        executor = ToolExecutor(registry)
        cell = _make_cell(executor=executor)
        rec = cell.execute_tool(
            "terminal", {"command": "echo hi"}, auto_consent=True
        )
        # Consent was granted (consented True in record); whether the
        # shell succeeded is environment-dependent, so assert the
        # consent layer worked.
        assert rec.consented is True
        hist = cell.consent.get_consent_history()
        assert hist[0]["granted"] is True

    def test_execution_records_error_in_immune(self, tmp_path):
        immune = ImmuneSystem()
        cell = _make_cell(executor=make_calculator_executor(), immune=immune)
        # Unknown tool → executor failure → immune event
        rec = cell.execute_tool("does_not_exist", {})
        assert rec.result_success is False
        # One error triggers quarantine (50% error rate threshold)
        assert immune.is_quarantined(cell.id) is True

    def test_comm_bus_broadcast(self, tmp_path):
        cell = _make_cell(executor=make_calculator_executor())
        cell.execute_tool("calculator", {"expression": "1+1"})
        outgoing = cell._comm.outgoing
        assert len(outgoing) == 1
        assert outgoing[0]["capability"] == "tool_result"
        assert outgoing[0]["payload"]["success"] is True

    def test_energy_tracking(self, tmp_path):
        energy = EnergyBudget(total_capacity=10.0)
        cell = _make_cell(executor=make_calculator_executor(), energy_budget=energy)
        energy.register(cell.id, priority=5)
        assert cell.request_energy(1.0) is True
        assert cell.energy_pressure() >= 0.0

    def test_request_scaling_without_morphogenesis(self, tmp_path):
        cell = _make_cell(executor=make_calculator_executor())
        result = cell.request_scaling(0.9)
        assert result["success"] is False
        assert "No morphogenesis" in result["error"]


# ===========================================================================
# MotorCell — process_message routing
# ===========================================================================


class TestMotorCellMessages:
    def test_identity(self):
        cell = _make_cell()
        results = cell.process_message({"action": "identity"})
        assert results[0]["cell_id"] == "motor-test"
        assert results[0]["kind"] == "limb"

    def test_execute(self, tmp_path):
        cell = _make_cell(executor=make_calculator_executor())
        results = cell.process_message({
            "action": "execute",
            "tool_name": "calculator",
            "arguments": {"expression": "3 * 3"},
        })
        assert results[0]["status"] == "ok"
        assert results[0]["output"] == "9"
        assert results[0]["consented"] is True

    def test_execute_error(self, tmp_path):
        cell = _make_cell(executor=make_calculator_executor())
        results = cell.process_message({
            "action": "execute",
            "tool_name": "does_not_exist",
        })
        assert results[0]["status"] == "error"
        assert "Unknown tool" in results[0]["error"]

    def test_classify(self, tmp_path):
        cell = _make_cell(executor=make_file_executor(tmp_path))
        results = cell.process_message({"action": "classify", "tool_name": "file_read"})
        assert results[0]["class"] == "read_only"

    def test_available_tools(self, tmp_path):
        cell = _make_cell(executor=make_file_executor(tmp_path))
        results = cell.process_message({"action": "available_tools"})
        assert "file_read" in results[0]["tools"]

    def test_action_history(self, tmp_path):
        cell = _make_cell(executor=make_calculator_executor())
        cell.execute_tool("calculator", {"expression": "1+1"})
        results = cell.process_message({"action": "action_history"})
        assert len(results[0]["records"]) == 1

    def test_consent_history(self, tmp_path):
        cell = _make_cell(executor=make_file_executor(tmp_path))
        cell.execute_tool("file_write", {"path": "a.txt", "content": "x"})
        results = cell.process_message({"action": "consent_history"})
        assert len(results[0]["decisions"]) == 1

    def test_report(self, tmp_path):
        cell = _make_cell(executor=make_calculator_executor())
        results = cell.process_message({"action": "report"})
        report = results[0]
        assert report["cell_id"] == "motor-test"
        assert report["kind"] == "limb"
        assert report["state"] == "active"
        assert report["quarantined"] is False
        assert "action" in report["organelles"]
        assert "consent" in report["organelles"]


# ===========================================================================
# Colony registration + orchestrator routing
# ===========================================================================


class TestMotorCellColony:
    def test_register_with_registry(self):
        registry = CellRegistry()
        cell = _make_cell(cell_id="m_reg")
        cell.register_with_colony(registry=registry)
        assert registry.get("m_reg") is cell

    def test_register_with_orchestrator(self):
        orch = CellOrchestrator()
        cell = _make_cell(cell_id="m_orch")
        cell.register_with_colony(orchestrator=orch)
        assert orch.get_cell("m_orch") is cell

    def test_register_with_energy(self):
        energy = EnergyBudget(total_capacity=10.0)
        cell = _make_cell(cell_id="m_energy", energy_budget=energy)
        cell.register_with_colony()
        assert cell.request_energy(0.5) is True

    def test_startup_idempotent(self):
        cell = MotorCell(cell_id="m_start")
        cell.startup()
        cell.startup()
        assert cell.state is CellState.ACTIVE

    def test_register_motor_with_orchestrator_creates_cell(self, tmp_path):
        orch = CellOrchestrator()
        cell = register_motor_with_orchestrator(
            orch,
            executor=make_calculator_executor(),
        )
        assert isinstance(cell, MotorCell)
        assert cell.state is CellState.ACTIVE
        assert orch.get_cell(cell.id) is cell

    def test_register_motor_with_orchestrator_existing_cell(self, tmp_path):
        orch = CellOrchestrator()
        cell = _make_cell(cell_id="m_pre", executor=make_calculator_executor())
        returned = register_motor_with_orchestrator(orch, cell=cell)
        assert returned is cell
        assert orch.get_cell("m_pre") is cell

    def test_register_with_energy_via_helper(self, tmp_path):
        orch = CellOrchestrator()
        energy = EnergyBudget(total_capacity=10.0)
        cell = register_motor_with_orchestrator(
            orch,
            executor=make_calculator_executor(),
            energy_budget=energy,
        )
        assert cell.request_energy(0.5) is True

    def test_select_cell_by_kind(self, tmp_path):
        orch = CellOrchestrator()
        cell = register_motor_with_orchestrator(
            orch, executor=make_calculator_executor()
        )
        found = orch.select_cell_by_kind("limb")
        assert found is cell
        found2 = orch.select_cell_by_kind(CellKind.LIMB)
        assert found2 is cell

    def test_route_task_by_capability(self, tmp_path):
        orch = CellOrchestrator()
        cell = register_motor_with_orchestrator(
            orch, executor=make_calculator_executor()
        )
        result = orch.route_task(
            "device_management",
            "run something",
            context={},
        )
        assert result["success"] is True
        assert result["cell_id"] == cell.id

    def test_query_registry_by_capability(self, tmp_path):
        orch = CellOrchestrator()
        cell = register_motor_with_orchestrator(
            orch, executor=make_calculator_executor()
        )
        matches = orch.query_registry_by_capability("device_management")
        assert cell in matches
        assert orch.query_registry_by_capability("coding") == []

    def test_list_active_cells_includes_motor(self, tmp_path):
        orch = CellOrchestrator()
        cell = register_motor_with_orchestrator(
            orch, executor=make_calculator_executor()
        )
        active = orch.list_active_cells()
        assert cell in active

    def test_capabilities_registered(self):
        caps = __import__("elara.bio.cell", fromlist=[
            "get_capabilities_for_cell_kind"
        ]).get_capabilities_for_cell_kind(CellKind.LIMB)
        assert "device_management" in caps
        assert "hardware_control" in caps


# ===========================================================================
# End-to-end: full consent flow with a real ApprovalManager
# ===========================================================================


class TestEndToEndConsentFlow:
    def test_pending_then_grant_flow(self, tmp_path):
        """Blocked first, then granted by the same cell's consent organelle."""
        from elara.tools.base import ToolResult

        registry = ToolRegistry()
        registry.register(FileWriteTool(tmp_path))
        executor = _FakeExecutor(
            registry, results={"file_write": ToolResult(success=True, output="ok")}
        )
        cell = _make_cell(executor=executor, cell_id="e2e")

        # 1. No consent → blocked
        rec1 = cell.execute_tool("file_write", {"path": "a.txt", "content": "1"})
        assert rec1.result_success is False
        assert rec1.consented is False

        # 2. Explicit approval → consented (consent layer records the grant)
        rec2 = cell.execute_tool(
            "file_write", {"path": "a.txt", "content": "2"}, user_response="yes"
        )
        assert rec2.consented is True

        # Consent history shows the full lifecycle
        hist = cell.consent.get_consent_history()
        assert len(hist) == 2
        assert hist[0]["granted"] is False
        assert hist[1]["granted"] is True

    def test_deceased_blocks_all_paths(self, tmp_path):
        cell = _make_cell(executor=make_calculator_executor())
        cell.demise()
        with pytest.raises(RuntimeError):
            cell.process_message({"action": "report"})

    def test_colony_report_after_activity(self, tmp_path):
        cell = _make_cell(executor=make_calculator_executor(), cell_id="e2e_r")
        cell.execute_tool("calculator", {"expression": "1+2"})
        report = cell.colony_report()
        assert report["action_history_count"] == 1
        assert report["state"] == "active"
        assert report["available_tools"] == ["calculator"]
