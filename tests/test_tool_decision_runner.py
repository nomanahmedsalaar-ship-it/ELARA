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



def test_runner_blocks_controlled_tool_when_approval_manager_is_missing():
    runner = make_runner()
    runner._is_controlled_tool = lambda _tool_name: True

    result = runner.run(
        ToolDecision(
            action="tool",
            tool_name="calculator",
            arguments={"expression": "8 * 5"},
        )
    )

    assert result is not None
    assert result.success is False
    assert "no trusted approval manager is configured" in result.error
