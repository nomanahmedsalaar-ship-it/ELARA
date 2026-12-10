from elara.tools import (
    CalculatorTool,
    FileEditTool,
    FileReadTool,
    ToolExecutor,
    ToolRegistry,
)
from elara.tools.approval import ToolApproval
from elara.tools.safety_policy import ToolSafetyPolicy


def test_executor_allows_read_only_tool(tmp_path):
    registry = ToolRegistry()
    registry.register(FileReadTool(tmp_path))

    test_file = tmp_path / "test.txt"
    test_file.write_text("hello", encoding="utf-8")

    executor = ToolExecutor(registry)

    result = executor.execute(
        "file_read",
        {"path": "test.txt"},
    )

    assert result.success is True
    assert result.output == "hello"


def test_executor_blocks_hardcoded_tool_approval(tmp_path):
    registry = ToolRegistry()
    registry.register(FileEditTool(tmp_path))

    executor = ToolExecutor(registry)

    result = executor.execute(
        "file_edit",
        {
            "path": "test.txt",
            "content": "hello",
        },
        approval=ToolApproval(
            tool_name="file_edit",
            approved=True,
        ),
    )

    assert result.success is False
    assert "CONTROLLED_ACTION_BLOCKED" in result.error


def test_executor_rejects_invalid_controlled_file_edit(tmp_path):
    registry = ToolRegistry()
    registry.register(FileEditTool(tmp_path))

    executor = ToolExecutor(registry)

    result = executor.execute(
        "file_edit",
        {},
    )

    assert result.success is False


def test_executor_allows_calculator():
    registry = ToolRegistry()
    registry.register(CalculatorTool())

    executor = ToolExecutor(registry)

    result = executor.execute(
        "calculator",
        {"expression": "2 + 2"},
    )

    assert result.success is True


def test_executor_preserves_custom_tool_exception():
    from elara.tools.base import Tool

    class BrokenTool(Tool):
        name = "broken"
        description = "Always fails"

        def execute(self, **arguments):
            raise RuntimeError("boom")

    registry = ToolRegistry()
    registry.register(BrokenTool())

    class AllowBrokenToolPolicy(ToolSafetyPolicy):
        READ_ONLY_TOOLS = ToolSafetyPolicy.READ_ONLY_TOOLS | {"broken"}

    executor = ToolExecutor(registry, safety_policy=AllowBrokenToolPolicy())

    result = executor.execute("broken")

    assert result.success is False
    assert result.error == "Tool execution failed: boom"
