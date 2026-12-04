from elara.tools import CalculatorTool, ToolExecutor, ToolRegistry
from elara.tools.base import Tool, ToolResult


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


def test_executor_converts_tool_exception_to_result():
    class BrokenTool(Tool):
        name = "broken"
        description = "Always fails"

        def execute(self, **arguments):
            raise RuntimeError("boom")

    registry = ToolRegistry()
    registry.register(BrokenTool())

    executor = ToolExecutor(registry)

    result = executor.execute("broken")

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


def test_executor_passes_validated_approval_to_terminal_tool():
    from types import SimpleNamespace

    from elara.tools.approval import ToolApproval
    from elara.tools.schema import ToolParameter, ToolSchema

    class TerminalStub(Tool):
        name = "terminal"
        description = "Test terminal approval forwarding"

        @property
        def schema(self):
            return ToolSchema(
                name=self.name,
                description=self.description,
                parameters=(
                    ToolParameter(
                        name="command",
                        type="string",
                        description="Command",
                        required=True,
                    ),
                ),
            )

        def execute(self, command="", approval=None, **kwargs):
            assert approval is not None
            return ToolResult(success=True, output=command)

    class AllowValidatedApproval:
        READ_ONLY_TOOLS = frozenset()
        CONTROLLED_WRITE_TOOLS = frozenset()
        RESTRICTED_TOOLS = frozenset({"terminal"})

        def validate(self, tool, arguments, approval=None):
            assert approval is not None
            assert approval.is_deterministically_approved
            return True, None

    registry = ToolRegistry()
    registry.register(TerminalStub())
    executor = ToolExecutor(registry, safety_policy=AllowValidatedApproval())
    decision = SimpleNamespace(
        execution_decision=True,
        request_id="request-1",
        target="echo safe",
        expiry_status="active",
        consumed_status="not_consumed",
        reason="",
    )
    approval = ToolApproval("terminal", approval_decision=decision)

    result = executor.execute(
        "terminal",
        {"command": "echo safe"},
        approval=approval,
    )

    assert result.success is True
    assert result.output == "echo safe"
