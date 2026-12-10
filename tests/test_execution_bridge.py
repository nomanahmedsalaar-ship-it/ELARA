from unittest.mock import Mock

from elara.execution.bridge import ExecutionBridge
from elara.execution.plan import ExecutionStep
from elara.tools.approval import ToolApproval
from elara.tools.approval_manager import ApprovalManager
from elara.tools.base import ToolResult


def make_step():
    return ExecutionStep(
        id="write",
        description="Write a file",
        tool_name="file_write",
        arguments=(("path", "notes.txt"), ("content", "hello")),
    )


def make_bridge():
    executor = Mock()
    executor.execute.return_value = ToolResult(success=True, output="executed")
    bridge = ExecutionBridge(
        executor=executor,
        approval_manager=ApprovalManager(),
    )
    return bridge, executor


def test_direct_execution_with_legacy_approval_is_blocked():
    bridge, executor = make_bridge()
    result = bridge.execute_with_approval(
        make_step(),
        ToolApproval(tool_name="file_write", approved=True),
    )

    assert result.success is False
    assert "CONTROLLED_ACTION_BLOCKED" in result.error
    executor.execute.assert_not_called()


def test_plain_yes_cannot_resume_pending_controlled_step():
    bridge, executor = make_bridge()
    step = make_step()
    pending = bridge.execute(step)
    assert pending.success is False
    assert pending.error.startswith("APPROVAL_REQUIRED:")

    result = bridge.provide_approval("YES")

    assert result.success is False
    assert "CONTROLLED_ACTION_BLOCKED" in result.error
    executor.execute.assert_not_called()


def test_plain_yes_cannot_resume_persisted_controlled_step():
    bridge, executor = make_bridge()
    step = make_step()
    request = bridge.approval_manager.create_request(
        action="file_write",
        target="notes.txt",
        description="Write notes.txt",
    )

    result = bridge.provide_approval_for_step(
        request.request_id,
        step,
        "YES",
    )

    assert result.success is False
    assert "CONTROLLED_ACTION_BLOCKED" in result.error
    executor.execute.assert_not_called()
