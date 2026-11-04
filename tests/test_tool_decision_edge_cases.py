from elara.tools.decision import ToolDecision
from elara.tools.decision_parser import ToolDecisionParser
from elara.tools.decision_validator import ToolDecisionValidator
from elara.tools.registry import ToolRegistry


def test_parser_reads_tool_arguments():
    decision = ToolDecisionParser().parse(
        '{"action":"tool","tool":"calculator","arguments":{"expression":"2 + 2"}}'
    )

    assert decision.is_tool_call
    assert decision.tool_name == "calculator"
    assert decision.arguments == {"expression": "2 + 2"}


def test_parser_defaults_missing_arguments_to_empty_dict():
    decision = ToolDecisionParser().parse(
        '{"action":"tool","tool":"calculator"}'
    )

    assert decision.arguments == {}


def test_validator_reports_missing_tool_name():
    validator = ToolDecisionValidator(ToolRegistry())

    errors = validator.validate(
        ToolDecision(
            action="tool",
            tool_name=None,
            arguments={},
        )
    )

    assert errors == ["Tool decision requires a tool name"]
