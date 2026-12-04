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


def test_controlled_action_requires_authenticated_runner_identity():
    from elara.tools.approval_manager import ApprovalManager

    registry = ToolRegistry()
    registry.register(CalculatorTool())
    runner = ToolDecisionRunner(
        validator=ToolDecisionValidator(registry),
        executor=ToolExecutor(registry),
        approval_manager=ApprovalManager(),
    )
    runner._is_controlled_tool = lambda _name: True

    result = runner.run(
        ToolDecision(action="tool", tool_name="calculator", arguments={"expression": "1+1"})
    )

    assert result is not None
    assert result.success is False
    assert "authenticated user and session identity" in result.error


def test_pending_approval_is_bound_to_complete_arguments():
    from elara.tools.approval_manager import ApprovalManager

    registry = ToolRegistry()
    registry.register(CalculatorTool())
    runner = ToolDecisionRunner(
        validator=ToolDecisionValidator(registry),
        executor=ToolExecutor(registry),
        approval_manager=ApprovalManager(),
        user_id="authenticated-user",
        session_id="session-123",
    )
    runner._is_controlled_tool = lambda _name: True
    decision = ToolDecision(
        action="tool", tool_name="calculator", arguments={"expression": "1+1"}
    )

    pending = runner.run(decision)
    assert pending is not None
    assert "APPROVAL_REQUIRED" in pending.error

    # ToolDecision is frozen, but its arguments mapping is mutable. A caller
    # changing it after approval was requested must invalidate that approval.
    decision.arguments["expression"] = "9*9"
    result = runner.provide_approval("yes")

    assert result.success is False
    assert "arguments changed" in result.error


def test_text_response_cannot_authorize_controlled_action():
    from elara.tools.approval_manager import ApprovalManager

    registry = ToolRegistry()
    registry.register(CalculatorTool())
    runner = ToolDecisionRunner(
        validator=ToolDecisionValidator(registry),
        executor=ToolExecutor(registry),
        approval_manager=ApprovalManager(),
        user_id="authenticated-user",
        session_id="session-123",
    )
    runner._is_controlled_tool = lambda _name: True
    pending = runner.run(
        ToolDecision(action="tool", tool_name="calculator", arguments={"expression": "1+1"})
    )
    assert pending is not None
    assert "APPROVAL_REQUIRED" in pending.error

    result = runner.provide_approval("yes")

    assert result.success is False
    assert "trusted Guardian human approval channel" in result.error
