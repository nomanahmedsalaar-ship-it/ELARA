from elara.tools import CalculatorTool, ToolExecutor, ToolRegistry
from elara.tools.base import Tool, ToolResult
from elara.tools.safety_policy import ToolSafetyPolicy


def make_registry() -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(CalculatorTool())
    return registry


def test_executor_runs_registered_tool():
    executor = ToolExecutor(make_registry())

    result = executor.execute(
        "calculator",
        {"expression": "20 + 22"},
    )

    assert result.success is True
    assert result.output == "42"


def test_executor_handles_unknown_tool():
    executor = ToolExecutor(make_registry())

    result = executor.execute(
        "does_not_exist",
        {},
    )

    assert result.success is False
    assert result.error == "Unknown tool: does_not_exist"


def test_executor_handles_missing_arguments():
    executor = ToolExecutor(make_registry())

    result = executor.execute("calculator")

    assert result.success is False
    assert result.error == "Missing required argument: expression"


def test_executor_blocks_unclassified_tool_before_execution():
    executed = False

    class UnclassifiedTool(Tool):
        name = "unclassified"
        description = "A tool that has no safety classification"

        def execute(self, **arguments):
            nonlocal executed
            executed = True
            return ToolResult(success=True, output="executed")

    registry = ToolRegistry()
    registry.register(UnclassifiedTool())
    executor = ToolExecutor(registry)

    result = executor.execute("unclassified")

    assert result.success is False
    assert result.error == "Tool not approved by safety policy: unclassified"
    assert executed is False


def test_executor_converts_tool_exception_to_result():
    class BrokenTool(Tool):
        name = "calculator"
        description = "A calculator implementation that raises"

        def execute(self, **arguments):
            raise RuntimeError("boom")

    class AllowCalculatorForTest(ToolSafetyPolicy):
        def validate(self, tool, arguments, approval=None):
            if tool.name == "calculator":
                return True, None
            return super().validate(tool, arguments, approval)

    registry = ToolRegistry()
    registry.register(BrokenTool())
    executor = ToolExecutor(registry, safety_policy=AllowCalculatorForTest())

    result = executor.execute("calculator")

    assert result.success is False
    assert result.error == "Tool execution failed: boom"


def test_executor_accepts_no_arguments():
    executor = ToolExecutor(make_registry())

    result = executor.execute(
        "calculator",
        None,
    )

    assert result.success is False
    assert result.error == "Missing required argument: expression"


def test_executor_rejects_invalid_argument_type():
    executor = ToolExecutor(make_registry())

    result = executor.execute(
        "calculator",
        {"expression": 123},
    )

    assert result.success is False
    assert result.error == "Invalid type for argument: expression; expected string"


def test_executor_rejects_unknown_argument():
    executor = ToolExecutor(make_registry())

    result = executor.execute(
        "calculator",
        {
            "expression": "2 + 2",
            "unknown": "value",
        },
    )

    assert result.success is False
    assert result.error == "Unknown argument: unknown"
