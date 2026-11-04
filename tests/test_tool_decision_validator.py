from elara.tools import (
    CalculatorTool,
    ToolDecision,
    ToolDecisionValidator,
    ToolRegistry,
)


def make_registry() -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(CalculatorTool())
    return registry


def test_validator_accepts_valid_tool_decision():
    validator = ToolDecisionValidator(make_registry())

    decision = ToolDecision(
        action="tool",
        tool_name="calculator",
        arguments={"expression": "10 + 5"},
    )

    assert validator.validate(decision) == []


def test_validator_accepts_response_decision():
    validator = ToolDecisionValidator(make_registry())

    decision = ToolDecision(action="response")

    assert validator.validate(decision) == []


def test_validator_rejects_unknown_tool():
    validator = ToolDecisionValidator(make_registry())

    decision = ToolDecision(
        action="tool",
        tool_name="unknown",
        arguments={},
    )

    assert validator.validate(decision) == [
        "Unknown tool: unknown"
    ]


def test_validator_rejects_missing_required_argument():
    validator = ToolDecisionValidator(make_registry())

    decision = ToolDecision(
        action="tool",
        tool_name="calculator",
        arguments={},
    )

    assert validator.validate(decision) == [
        "Missing required argument: expression"
    ]


def test_validator_rejects_unknown_argument():
    validator = ToolDecisionValidator(make_registry())

    decision = ToolDecision(
        action="tool",
        tool_name="calculator",
        arguments={
            "expression": "2 + 2",
            "unexpected": "value",
        },
    )

    assert validator.validate(decision) == [
        "Unknown argument: unexpected"
    ]


def test_validator_handles_none_arguments():
    validator = ToolDecisionValidator(make_registry())

    decision = ToolDecision(
        action="tool",
        tool_name="calculator",
        arguments=None,
    )

    assert validator.validate(decision) == [
        "Missing required argument: expression"
    ]


def test_validator_rejects_invalid_action():
    validator = ToolDecisionValidator(make_registry())

    decision = ToolDecision(action="invalid")

    assert validator.validate(decision) == [
        "Invalid decision action"
    ]

def test_validator_rejects_missing_tool_name():
    validator = ToolDecisionValidator(make_registry())

    decision = ToolDecision(
        action="tool",
        tool_name=None,
        arguments={},
    )

    assert validator.validate(decision) == [
        "Tool decision requires a tool name"
    ]
