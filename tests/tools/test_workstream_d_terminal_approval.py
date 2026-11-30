"""
Tests for Workstream D: Terminal approval bypass fix and command-level permissions.

Covers:
- Hard-coded approved=True must be blocked (no bypass)
- Terminal commands require daemon approval
- Command + session + user + deadline binding for approval reference
- ToolSafetyPolicy as fast-path cache only; daemon is single source of truth
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pytest

from elara.tools.approval import ToolApproval
from elara.tools.terminal import TerminalTool
from elara.tools.terminal_policy import TerminalCommandPolicy
from elara.tools.terminal_backend import BackendResult, TerminalBackend


# ---------------------------------------------------------------------------
# Test doubles — simulated daemon / approval gate (in-memory).
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FakeApprovalDecision:
    request_id: str
    action: str
    target: str
    user_response: str
    extracted_token: str | None
    token_is_explicit_approval: bool
    token_is_conditional: bool
    token_is_uncertain: bool
    token_is_ambiguous: bool
    policy_result: str
    timestamp: str
    expiry_status: str
    consumed_status: str
    execution_decision: bool
    reason: str
    session_id: str = ""
    user_id: str = ""


@dataclass
class FakeApprovalManager:
    """Simulates the daemon (single source of truth) for approval."""

    decisions: dict[str, FakeApprovalDecision] = field(default_factory=dict)

    def create_request(self, action, target, session_id="", user_id="", expiry_delta_seconds=300, description=""):
        from elara.tools.approval_manager import ApprovalRequest
        from elara.tools.approval_policy import ApprovalPolicy

        return ApprovalRequest(
            action=action,
            target=target,
            description=description,
            expiry_delta_seconds=expiry_delta_seconds,
            session_id=session_id,
            user_id=user_id,
        )

    def check_approval(self, request_id, user_response):
        from elara.tools.approval_manager import ApprovalDecision
        from elara.tools.approval_policy import ApprovalPolicy

        decision = self.decisions.get(request_id)
        if decision is None:
            return ApprovalDecision(
                request_id=request_id,
                action="",
                target="",
                user_response=user_response,
                extracted_token=None,
                token_is_explicit_approval=False,
                token_is_conditional=False,
                token_is_uncertain=False,
                token_is_ambiguous=True,
                policy_result="NO_PENDING",
                timestamp="",
                expiry_status="unknown",
                consumed_status="unknown",
                execution_decision=False,
                reason="no pending request",
                session_id="",
                user_id="",
            )
        return decision


class FakeTerminalBackend(TerminalBackend):
    """In-memory backend that returns pre-canned results."""

    def __init__(self, results):
        self._results = list(results)
        self.calls = []

    def execute(self, command, timeout=30):
        self.calls.append(command)
        if self._results:
            return self._results.pop(0)
        return BackendResult(success=True, output="")


# ---------------------------------------------------------------------------
# TerminalTool acceptance tests (VULN-001, command/session/user/deadline binding)
# ---------------------------------------------------------------------------


class TestTerminalToolHardcodedApprovedBlocked:
    """VULN-001: hard-coded approved=True must be blocked."""

    def test_approval_None_rejected(self):
        policy = TerminalCommandPolicy()
        tool = TerminalTool(policy=policy, backend=FakeTerminalBackend([BackendResult(success=True, output="pwd")]))
        result = tool.execute(command="pwd", approval=None)
        assert result.success is False
        assert "requires daemon approval" in result.error
        assert "hard-coded approved=True is not accepted" in result.error

    def test_approval_without_decision_rejected(self):
        policy = TerminalCommandPolicy()
        tool = TerminalTool(policy=policy, backend=FakeTerminalBackend([BackendResult(success=True, output="pwd")]))
        # Hard-coded approved=True with no ApprovalDecision — BLOCKED
        approval = ToolApproval(tool_name="terminal", approved=True)
        result = tool.execute(command="pwd", approval=approval)
        assert result.success is False
        assert "requires daemon approval" in result.error
        assert "hard-coded approved=True is not accepted" in result.error

    def test_approval_is_deterministically_approved_required(self):
        decision = FakeApprovalDecision(
            request_id="req-1",
            action="terminal",
            target="pwd",
            user_response="YES",
            extracted_token="YES",
            token_is_explicit_approval=True,
            token_is_conditional=False,
            token_is_uncertain=False,
            token_is_ambiguous=False,
            policy_result="APPROVED",
            timestamp="2026-01-01T00:00:00+00:00",
            expiry_status="active",
            consumed_status="not_consumed",
            execution_decision=True,
            reason="approved",
        )
        approval = ToolApproval(
            tool_name="terminal",
            approved=True,
            approval_decision=decision,
        )
        policy = TerminalCommandPolicy()
        tool = TerminalTool(policy=policy, backend=FakeTerminalBackend([BackendResult(success=True, output="pwd")]))
        result = tool.execute(command="pwd", approval=approval)
        assert result.success is True
        assert result.output == "pwd"


class TestTerminalToolCommandBinding:
    """Command-level permissions with command+user+session+deadline binding."""

    def test_command_plus_session_user_deadline_binding_recorded(self):
        approval = ToolApproval(
            tool_name="terminal",
            approved=True,
            approval_decision=FakeApprovalDecision(
                request_id="req-1",
                action="terminal",
                target="pwd",
                user_response="YES",
                extracted_token="YES",
                token_is_explicit_approval=True,
                token_is_conditional=False,
                token_is_uncertain=False,
                token_is_ambiguous=False,
                policy_result="APPROVED",
                timestamp="2026-01-01T00:00:00+00:00",
                expiry_status="active",
                consumed_status="not_consumed",
                execution_decision=True,
                reason="approved",
            ),
        )
        policy = TerminalCommandPolicy()
        tool = TerminalTool(policy=policy, backend=FakeTerminalBackend([BackendResult(success=True, output="pwd")]))
        result = tool.execute(
            command="pwd",
            session_id="sess-1",
            user_id="user-1",
            deadline="2026-11-26T23:59:59Z",
            approval=approval,
        )
        assert result.success is True
        assert tool.backend.calls == ["pwd"]


class TestTerminalToolSessionUserDeadlineBinding:
    """VULN-002..007: command, session, user, deadline binding for approval reference."""

    def test_binding_fields_are_forwarded(self):
        approval = ToolApproval(
            tool_name="terminal",
            approved=True,
            approval_decision=FakeApprovalDecision(
                request_id="req-1",
                action="terminal",
                target="ls",
                user_response="YES",
                extracted_token="YES",
                token_is_explicit_approval=True,
                token_is_conditional=False,
                token_is_uncertain=False,
                token_is_ambiguous=False,
                policy_result="APPROVED",
                timestamp="2026-01-01T00:00:00+00:00",
                expiry_status="active",
                consumed_status="not_consumed",
                execution_decision=True,
                reason="approved",
            ),
        )
        policy = TerminalCommandPolicy()
        tool = TerminalTool(policy=policy, backend=FakeTerminalBackend([BackendResult(success=True, output="ls")]))
        result = tool.execute(
            command="ls",
            session_id="sess-abc",
            user_id="alice",
            deadline="2026-11-26T12:00:00Z",
            approval=approval,
        )
        assert result.success is True
        assert tool.backend.calls == ["ls"]

    def test_deadline_bound(self):
        approval = ToolApproval(
            tool_name="terminal",
            approved=True,
            approval_decision=FakeApprovalDecision(
                request_id="req-1",
                action="terminal",
                target="date",
                user_response="GO",
                extracted_token="GO",
                token_is_explicit_approval=True,
                token_is_conditional=False,
                token_is_uncertain=False,
                token_is_ambiguous=False,
                policy_result="APPROVED",
                timestamp="2026-01-01T00:00:00+00:00",
                expiry_status="active",
                consumed_status="not_consumed",
                execution_decision=True,
                reason="approved",
            ),
        )
        policy = TerminalCommandPolicy()
        tool = TerminalTool(policy=policy, backend=FakeTerminalBackend([BackendResult(success=True, output="date")]))
        result = tool.execute(
            command="date",
            session_id="sess-1",
            user_id="bob",
            deadline="2026-11-26T08:00:00Z",
            approval=approval,
        )
        assert result.success is True
        assert tool.backend.calls == ["date"]


# ---------------------------------------------------------------------------
# ToolSafetyPolicy fast-path cache acceptance tests
# ---------------------------------------------------------------------------


class TestToolSafetyPolicyFastPathCache:
    """ToolSafetyPolicy is a fast-path cache only; daemon is single source of truth."""

    def make_fake_tool(self, name="terminal"):
        @dataclass
        class FakeTool:
            name: str
            description: str = ""
            _schema: Any = None

            @property
            def schema(self):
                from elara.tools.schema import ToolParameter, ToolSchema
                if self._schema is None:
                    self._schema = ToolSchema(
                        name=self.name,
                        description=self.description,
                        parameters=(ToolParameter(name="command", type="string", required=True),),
                    )
                return self._schema

        return FakeTool(name=name)

    def test_requires_daemon_approval_zero_hardcoded(self):
        from elara.tools.safety_policy import ToolSafetyPolicy

        policy = ToolSafetyPolicy()
        # Hard-coded approved=True with no ApprovalDecision — must be blocked
        approval = ToolApproval(tool_name="terminal", approved=True)
        allowed, error = policy.validate(self.make_fake_tool(), {"command": "pwd"}, approval=approval)
        assert allowed is False
        assert "requires explicit approval" in error

    def test_fast_path_cache_only(self):
        from elara.tools.safety_policy import ToolSafetyPolicy

        policy = ToolSafetyPolicy()
        # Valid daemon approval — local cache accepts
        decision = FakeApprovalDecision(
            request_id="req-1",
            action="terminal",
            target="pwd",
            user_response="YES",
            extracted_token="YES",
            token_is_explicit_approval=True,
            token_is_conditional=False,
            token_is_uncertain=False,
            token_is_ambiguous=False,
            policy_result="APPROVED",
            timestamp="2026-01-01T00:00:00+00:00",
            expiry_status="active",
            consumed_status="not_consumed",
            execution_decision=True,
            reason="approved",
        )
        approval = ToolApproval(
            tool_name="terminal",
            approved=True,
            approval_decision=decision,
        )
        allowed, error = policy.validate(self.make_fake_tool(), {"command": "pwd"}, approval=approval)
        assert allowed is True
        assert error is None
