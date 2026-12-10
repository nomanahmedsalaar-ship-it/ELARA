"""
Approval wiring tests for ElaraCore.execute_tool().

These tests verify that controlled file tools (file_write, file_edit) can be
executed through ElaraCore only when an approval token is supplied, and that
the token is honoured end-to-end through the safety policy.
"""

from __future__ import annotations

from elara.core import ElaraCore
from elara.tools import ToolApproval, ToolRegistry, FileEditTool, FileWriteTool


# ============================================================
# Helpers
# ============================================================

def _make_core_with_file_tools(workspace):
    """Build an ElaraCore whose registry holds the controlled file tools."""
    registry = ToolRegistry()
    registry.register(FileWriteTool(workspace=workspace))
    registry.register(FileEditTool(workspace=workspace))
    return ElaraCore(
        tool_registry=registry,
        memory_path=workspace / "memory.json",
    )


# ============================================================
# FileWrite (no write without approval)
# ============================================================

class TestFileWriteApprovalWiring:
    """file_write must remain blocked until Guardian approval is integrated."""

    def test_write_without_approval_fails(self, tmp_path):
        core = _make_core_with_file_tools(tmp_path)
        manager = core.approval_manager

        result = core.execute_tool(
            "file_write",
            {"path": "test.txt", "content": "hello"},
        )
        assert result.success is False
        assert "CONTROLLED_ACTION_BLOCKED" in result.error

    def test_legacy_yes_approval_cannot_write_file(self, tmp_path):
        core = _make_core_with_file_tools(tmp_path)
        manager = core.approval_manager
        request = manager.create_request(
            action="file_write",
            target="approved.txt",
            description="Write an approved file",
        )
        decision = manager.check_approval(request.request_id, "YES")
        assert decision.policy_result == "APPROVED"

        legacy_token = ToolApproval(
            tool_name="file_write",
            approved=True,
            approval_decision=decision,
        )
        result = core.execute_tool(
            "file_write",
            {"path": "approved.txt", "content": "must remain blocked"},
            approval_token=legacy_token,
        )
        assert result.success is False
        assert "CONTROLLED_ACTION_BLOCKED" in result.error
        assert not (tmp_path / "approved.txt").exists()


# ============================================================
# FileEdit (no edit without approval)
# ============================================================

class TestFileEditApprovalWiring:
    """file_edit must remain blocked until Guardian approval is integrated."""

    def test_edit_without_approval_fails(self, tmp_path):
        core = _make_core_with_file_tools(tmp_path)

        result = core.execute_tool(
            "file_edit",
            {"path": "test.txt", "content": "hello"},
        )
        assert result.success is False
        assert "CONTROLLED_ACTION_BLOCKED" in result.error

    def test_legacy_yes_approval_cannot_edit_file(self, tmp_path):
        core = _make_core_with_file_tools(tmp_path)
        target = tmp_path / "test.txt"
        target.write_text("original", encoding="utf-8")
        request = core.approval_manager.create_request(
            action="file_edit",
            target="test.txt",
            description="Edit a file",
        )
        decision = core.approval_manager.check_approval(request.request_id, "YES")
        assert decision.policy_result == "APPROVED"

        legacy_token = ToolApproval(
            tool_name="file_edit",
            approved=True,
            approval_decision=decision,
        )
        result = core.execute_tool(
            "file_edit",
            {"path": "test.txt", "content": "must remain blocked"},
            approval_token=legacy_token,
        )
        assert result.success is False
        assert "CONTROLLED_ACTION_BLOCKED" in result.error
        assert target.read_text(encoding="utf-8") == "original"
