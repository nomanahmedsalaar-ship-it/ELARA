from __future__ import annotations

from elara.tools.approval import ToolApproval
from elara.tools.approval_manager import ApprovalManager
from elara.tools.base import Tool, ToolResult
from elara.tools.executor import ToolExecutor
from elara.tools.registry import ToolRegistry
from elara.tools.schema import ToolParameter, ToolSchema


class RecordingProtectedTool(Tool):
    name = "file_edit"
    description = "Test protected file edit"

    def __init__(self) -> None:
        self.calls = 0

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(name="path", type="string"),
                ToolParameter(name="content", type="string"),
            ),
        )

    def execute(self, **arguments) -> ToolResult:
        self.calls += 1
        return ToolResult(success=True, output="executed")


def test_direct_executor_blocks_legacy_yes_approval() -> None:
    tool = RecordingProtectedTool()
    registry = ToolRegistry()
    registry.register(tool)
    executor = ToolExecutor(registry)

    manager = ApprovalManager()
    request = manager.create_request(
        action="file_edit",
        target="/tmp/important.txt",
        user_id="user-1",
        session_id="session-1",
    )
    decision = manager.check_approval(request.request_id, "YES")
    assert decision.execution_decision is True

    result = executor.execute(
        "file_edit",
        {"path": "/tmp/important.txt", "content": "changed"},
        approval=ToolApproval(
            tool_name="file_edit",
            approved=True,
            approval_decision=decision,
        ),
        user_id="user-1",
    )

    assert result.success is False
    assert result.error is not None
    assert result.error.startswith("CONTROLLED_ACTION_BLOCKED:")
    assert tool.calls == 0


def test_direct_executor_blocks_protected_tool_without_approval() -> None:
    tool = RecordingProtectedTool()
    registry = ToolRegistry()
    registry.register(tool)
    executor = ToolExecutor(registry)

    result = executor.execute(
        "file_edit",
        {"path": "/tmp/important.txt", "content": "changed"},
    )

    assert result.success is False
    assert result.error is not None
    assert result.error.startswith("CONTROLLED_ACTION_BLOCKED:")
    assert tool.calls == 0
