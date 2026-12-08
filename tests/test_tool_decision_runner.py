from elara.tools import (
    CalculatorTool,
    ToolDecision,
    ToolDecisionRunner,
    ToolDecisionValidator,
    ToolExecutor,
    ToolRegistry,
)


def make_runner() -> ToolDecisionRunner:
    registry = ToolRegistry()
    registry.register(CalculatorTool())

    validator = ToolDecisionValidator(registry)
    executor = ToolExecutor(registry)

    return ToolDecisionRunner(
        validator=validator,
        executor=executor,
    )


def test_runner_executes_valid_tool_decision():
    runner = make_runner()

    result = runner.run(
        ToolDecision(
            action="tool",
            tool_name="calculator",
            arguments={"expression": "8 * 5"},
        )
    )

    assert result is not None
    assert result.success is True
    assert result.output == "40"


def test_runner_rejects_unknown_tool():
    runner = make_runner()

    result = runner.run(
        ToolDecision(
            action="tool",
            tool_name="unknown",
            arguments={},
        )
    )

    assert result is not None
    assert result.success is False
    assert result.error == "Unknown tool: unknown"


def test_runner_rejects_invalid_arguments():
    runner = make_runner()

    result = runner.run(
        ToolDecision(
            action="tool",
            tool_name="calculator",
            arguments={"wrong": "value"},
        )
    )

    assert result is not None
    assert result.success is False
    assert result.error == "Missing required argument: expression; Unknown argument: wrong"


def test_runner_does_not_execute_response_decision():
    runner = make_runner()

    result = runner.run(
        ToolDecision(action="response")
    )

    assert result is None

def test_runner_rejects_missing_tool_name():
    runner = make_runner()

    result = runner.run(
        ToolDecision(
            action="tool",
            tool_name=None,
            arguments={},
        )
    )

    assert result is not None
    assert result.success is False
    assert result.error == "Tool decision requires a tool name"


def test_controlled_tool_fails_closed_even_with_legacy_approval_manager():
    from unittest.mock import Mock
    from elara.tools.approval_manager import ApprovalManager

    validator = Mock()
    validator.validate.return_value = []
    executor = Mock()
    runner = ToolDecisionRunner(
        validator=validator,
        executor=executor,
        approval_manager=ApprovalManager(),
    )

    result = runner.run(
        ToolDecision(
            action="tool",
            tool_name="terminal",
            arguments={"command": "echo unsafe"},
        ),
        user_id="member@example.test",
    )

    assert result is not None
    assert result.success is False
    assert "CONTROLLED_ACTION_BLOCKED" in result.error
    executor.execute.assert_not_called()


def test_plain_text_approval_cannot_execute_controlled_tool():
    from unittest.mock import Mock
    from elara.tools.approval_manager import ApprovalManager

    validator = Mock()
    validator.validate.return_value = []
    executor = Mock()
    runner = ToolDecisionRunner(
        validator=validator,
        executor=executor,
        approval_manager=ApprovalManager(),
    )

    result = runner.run(
        ToolDecision(
            action="tool",
            tool_name="terminal",
            arguments={"command": "echo unsafe"},
        ),
        user_id="member@example.test",
    )
    assert result is not None and not result.success

    follow_up = runner.provide_approval("YES")
    assert not follow_up.success
    executor.execute.assert_not_called()
