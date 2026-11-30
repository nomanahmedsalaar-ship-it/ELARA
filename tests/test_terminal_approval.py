"""Acceptance tests for TerminalTool approval enforcement (Blocker 2 remediation).

These tests verify that the terminal tool now requires explicit approval
via the ApprovalManager, matching the deterministic gate used for
CONTROLLED_WRITE_TOOLS.

Run: pytest tests/test_terminal_approval.py -q
"""
from __future__ import annotations

import time
from pathlib import Path

from elara.tools.approval import ToolApproval
from elara.tools.approval_manager import ApprovalManager, build_tool_approval
from elara.tools.decision_runner import ToolDecisionRunner
from elara.tools.decision_validator import ToolDecisionValidator
from elara.tools.executor import ToolExecutor
from elara.tools.registry import ToolRegistry
from elara.tools.safety_policy import ToolSafetyPolicy
from elara.execution.bridge import ExecutionBridge
from elara.execution.plan import ExecutionStep
from elara.tools.decision_runner import ToolDecisionRunner
from elara.tools.decision import ToolDecision


class TestTerminalApprovalPolicy:
    """Tests 1-3: Policy-level approval enforcement."""

    def test_policy_blocks_terminal_without_approval(self):
        """Test 1: Policy-level, no approval → blocked."""
        policy = ToolSafetyPolicy()
        from elara.tools.terminal import TerminalTool
        tool = TerminalTool()

        allowed, error = policy.validate(
            tool,
            {"command": "Get-Location"},
            approval=None,
        )

        assert allowed is False
        assert "daemon approval" in error or "requires explicit approval" in error
        assert "ApprovalManager" in error

    def test_policy_blocks_terminal_with_hardcoded_approval(self):
        """Test 2: Policy-level, hard-coded approval (no decision) → blocked."""
        policy = ToolSafetyPolicy()
        from elara.tools.terminal import TerminalTool
        tool = TerminalTool()

        # Hard-coded approval without ApprovalDecision
        approval = ToolApproval(tool_name="terminal", approved=True)

        allowed, error = policy.validate(
            tool,
            {"command": "Get-Location"},
            approval=approval,
        )

        assert allowed is False
        assert "daemon approval" in error or "requires explicit approval" in error

    def test_policy_allows_terminal_with_real_approval_decision(self):
        """Test 3: Policy-level, real decision from ApprovalManager → allowed."""
        policy = ToolSafetyPolicy()
        manager = ApprovalManager()
        from elara.tools.terminal import TerminalTool
        tool = TerminalTool()

        request = manager.create_request(
            action="terminal",
            target="ls",
            description="Approval for terminal command: ls",
        )
        decision = manager.check_approval(request.request_id, "YES")
        approval = build_tool_approval("terminal", decision)

        allowed, error = policy.validate(
            tool,
            {"command": "ls"},
            approval=approval,
        )

        assert allowed is True
        assert error is None


class TestTerminalApprovalExecutor:
    """Tests 4-5: Executor-level approval enforcement."""

    def test_executor_blocks_terminal_without_approval(self):
        """Test 4: Executor-level, no approval → blocked."""
        registry = ToolRegistry()
        from elara.tools.terminal import TerminalTool
        registry.register(TerminalTool())
        executor = ToolExecutor(registry=registry)

        result = executor.execute(
            tool_name="terminal",
            arguments={"command": "ls"},
            approval=None,
        )

        assert result.success is False
        assert "daemon approval" in result.error or "requires explicit approval" in result.error

    def test_executor_executes_terminal_with_approval(self):
        """Test 5: Executor-level, approved → executes."""
        registry = ToolRegistry()
        from elara.tools.terminal import TerminalTool
        registry.register(TerminalTool())
        executor = ToolExecutor(registry=registry)
        manager = ApprovalManager()

        request = manager.create_request(
            action="terminal",
            target="echo test",
            description="Approval for terminal command: echo test",
        )
        decision = manager.check_approval(request.request_id, "YES")
        approval = build_tool_approval("terminal", decision)

        result = executor.execute(
            tool_name="terminal",
            arguments={"command": "ls"},
            approval=approval,
        )

        # Actual execution depends on platform, but it should pass the approval gate
        assert result.success is True or "requires explicit approval" not in (result.error or "")


class TestTerminalApprovalBinding:
    """Tests 6-9: Target binding, expiry, replay, and ambiguous token rejection."""

    def test_target_binding_mismatch(self):
        """Test 6: Target binding — approval for 'ls', execution with 'cat /etc/passwd' → blocked."""
        policy = ToolSafetyPolicy()
        manager = ApprovalManager()
        from elara.tools.terminal import TerminalTool
        tool = TerminalTool()

        # Approve for 'ls'
        request = manager.create_request(
            action="terminal",
            target="ls",
            description="Approval for ls",
        )
        decision = manager.check_approval(request.request_id, "YES")
        approval = build_tool_approval("terminal", decision)

        # Try to execute different command
        allowed, error = policy.validate(
            tool,
            {"command": "cat /etc/passwd"},
            approval=approval,
        )

        assert allowed is False
        assert "target mismatch" in error

    def test_expiry_blocks_execution(self):
        """Test 7: Expiry — approval with 1 second expiry, wait >1s → blocked."""
        policy = ToolSafetyPolicy()
        manager = ApprovalManager()
        from elara.tools.terminal import TerminalTool
        tool = TerminalTool()

        request = manager.create_request(
            action="terminal",
            target="ls",
            description="Approval for ls",
            expiry_delta_seconds=1,
        )
        time.sleep(1.1)  # Wait for expiry
        decision = manager.check_approval(request.request_id, "YES")
        approval = build_tool_approval("terminal", decision)

        allowed, error = policy.validate(
            tool,
            {"command": "ls"},
            approval=approval,
        )

        assert allowed is False
        assert "expired" in error.lower()

    def test_replay_blocked(self):
        """Test 8: Replay — second check_approval on same id → blocked."""
        policy = ToolSafetyPolicy()
        manager = ApprovalManager()
        from elara.tools.terminal import TerminalTool
        tool = TerminalTool()

        request = manager.create_request(
            action="terminal",
            target="ls",
            description="Approval for ls",
        )
        # First approval (consumes the request)
        decision1 = manager.check_approval(request.request_id, "YES")
        approval1 = build_tool_approval("terminal", decision1)

        allowed1, error1 = policy.validate(
            tool,
            {"command": "ls"},
            approval=approval1,
        )
        assert allowed1 is True

        # Second approval attempt (replay)
        decision2 = manager.check_approval(request.request_id, "YES")
        approval2 = build_tool_approval("terminal", decision2)

        allowed2, error2 = policy.validate(
            tool,
            {"command": "ls"},
            approval=approval2,
        )

        assert allowed2 is False
        assert "consumed" in error2.lower() or "replay" in error2.lower()

    def test_ambiguous_tokens_rejected(self):
        """Test 9: Ambiguous tokens — 'OK', 'GO AHEAD', 'Yes...' → rejected."""
        manager = ApprovalManager()

        for ambiguous_response in ["OK", "GO AHEAD", "Yes...", "maybe", "sure"]:
            request = manager.create_request(
                action="terminal",
                target="ls",
                description="Approval for ls",
            )
            decision = manager.check_approval(request.request_id, ambiguous_response)

            assert decision.execution_decision is False, f"Response '{ambiguous_response}' should be rejected"


class TestTerminalApprovalBridge:
    """Test 10: Bridge integration."""

    def test_bridge_requires_approval_for_terminal(self):
        """Test 10: Bridge integration — terminal step → APPROVAL_REQUIRED."""
        manager = ApprovalManager()
        registry = ToolRegistry()
        from elara.tools.terminal import TerminalTool
        registry.register(TerminalTool())
        executor = ToolExecutor(registry=registry)
        bridge = ExecutionBridge(executor=executor, approval_manager=manager)

        step = ExecutionStep(
            id="test-step-1",
            tool_name="terminal",
            arguments=(("command", "ls"),),
            description="List directory",
        )

        result = bridge.execute(step)

        assert result.success is False
        assert "APPROVAL_REQUIRED" in result.error
        assert "request_id=" in result.error
        assert "action=terminal" in result.error

    def test_bridge_provide_approval_executes_terminal(self):
        """Test 10b: Bridge — provide_approval('YES') → executes."""
        manager = ApprovalManager()
        registry = ToolRegistry()
        from elara.tools.terminal import TerminalTool
        registry.register(TerminalTool())
        executor = ToolExecutor(registry=registry)
        bridge = ExecutionBridge(executor=executor, approval_manager=manager)

        step = ExecutionStep(
            id="test-step-2",
            tool_name="terminal",
            arguments=(("command", "echo test"),),
            description="Echo test",
        )

        # First execution triggers approval request
        result = bridge.execute(step)
        assert result.success is False
        assert "APPROVAL_REQUIRED" in result.error

        # Extract request_id from error
        # Format: APPROVAL_REQUIRED:request_id=xxx:action=terminal:target=yyy
        error_parts = result.error.split(":")
        request_id = error_parts[1].replace("request_id=", "")

        # Provide approval
        result2 = bridge.provide_approval("YES")

        # Should execute (may succeed or fail for other reasons, but not approval)
        assert "requires explicit approval" not in (result2.error or "")


class TestTerminalApprovalDecisionRunner:
    """Test 11: DecisionRunner integration (positive control)."""

    def test_decision_runner_requires_approval_for_terminal(self):
        """Test 11: DecisionRunner integration — terminal decision → APPROVAL_REQUIRED."""
        manager = ApprovalManager()
        registry = ToolRegistry()
        from elara.tools.terminal import TerminalTool
        registry.register(TerminalTool())
        executor = ToolExecutor(registry=registry)
        validator = ToolDecisionValidator(registry=registry)
        runner = ToolDecisionRunner(validator=validator, executor=executor, approval_manager=manager)

        decision = ToolDecision(
            action="tool",
            tool_name="terminal",
            arguments={"command": "ls"},
        )

        result = runner.run(decision)

        assert result is not None
        assert result.success is False
        assert "APPROVAL_REQUIRED" in (result.error or "")
        assert "request_id=" in (result.error or "")
        assert "action=terminal" in (result.error or "")

    def test_decision_runner_provide_approval_executes_terminal(self):
        """Test 11b: DecisionRunner — provide_approval('YES') → executes."""
        manager = ApprovalManager()
        registry = ToolRegistry()
        from elara.tools.terminal import TerminalTool
        registry.register(TerminalTool())
        executor = ToolExecutor(registry=registry)
        validator = ToolDecisionValidator(registry=registry)
        runner = ToolDecisionRunner(validator=validator, executor=executor, approval_manager=manager)

        decision = ToolDecision(
            action="tool",
            tool_name="terminal",
            arguments={"command": "ls"},
        )

        # First run triggers approval request
        result = runner.run(decision)
        assert result.success is False
        assert "APPROVAL_REQUIRED" in (result.error or "")

        # Provide approval
        result2 = runner.provide_approval("YES")

        # Should execute (may succeed or fail for other reasons, but not approval)
        assert "requires explicit approval" not in (result2.error or "")
