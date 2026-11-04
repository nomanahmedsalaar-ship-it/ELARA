import pytest

from elara.tools.decision_parser import ToolDecisionParser


def test_parser_accepts_raw_response_json():
    decision = ToolDecisionParser().parse(
        '{"action":"response","message":"Hello"}'
    )

    assert decision.is_response
    assert decision.message == "Hello"


def test_parser_accepts_raw_tool_json():
    decision = ToolDecisionParser().parse(
        '{"action":"tool","tool":"calculator","arguments":{"expression":"25 * 4"}}'
    )

    assert decision.action == "tool"
    assert decision.tool_name == "calculator"
    assert decision.arguments == {"expression": "25 * 4"}


def test_parser_accepts_json_code_fence():
    decision = ToolDecisionParser().parse(
        '```json\n{"action":"response","message":"Hello"}\n```'
    )

    assert decision.is_response
    assert decision.message == "Hello"


def test_parser_accepts_plain_code_fence():
    decision = ToolDecisionParser().parse(
        '```\n{"action":"tool","tool":"calculator","arguments":{"expression":"2 + 2"}}\n```'
    )

    assert decision.action == "tool"
    assert decision.tool_name == "calculator"


def test_parser_rejects_empty_content():
    with pytest.raises(ValueError, match="cannot be empty"):
        ToolDecisionParser().parse("   ")


def test_parser_rejects_invalid_json():
    with pytest.raises(ValueError, match="valid JSON"):
        ToolDecisionParser().parse("not json")


def test_parser_rejects_non_object_json():
    with pytest.raises(ValueError, match="JSON object"):
        ToolDecisionParser().parse("[]")
