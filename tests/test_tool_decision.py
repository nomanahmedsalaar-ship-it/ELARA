import pytest

from elara.tools import ToolDecisionParser


def test_parser_reads_tool_decision():
    parser = ToolDecisionParser()

    decision = parser.parse(
        '{"action":"tool","tool":"calculator","arguments":{"expression":"2 + 2"}}'
    )

    assert decision.is_tool_call is True
    assert decision.tool_name == "calculator"
    assert decision.arguments == {"expression": "2 + 2"}


def test_parser_reads_response_decision():
    parser = ToolDecisionParser()

    decision = parser.parse(
        '{"action":"response","message":"Done"}'
    )

    assert decision.is_response is True
    assert decision.tool_name is None
    assert decision.arguments is None
    assert decision.message == "Done"


def test_parser_defaults_tool_arguments_to_empty_object():
    parser = ToolDecisionParser()

    decision = parser.parse(
        '{"action":"tool","tool":"calculator"}'
    )

    assert decision.arguments == {}


def test_parser_rejects_empty_response():
    parser = ToolDecisionParser()

    with pytest.raises(
        ValueError,
        match="Brain response cannot be empty",
    ):
        parser.parse("")


def test_parser_rejects_invalid_json():
    parser = ToolDecisionParser()

    with pytest.raises(
        ValueError,
        match="Brain response must be valid JSON",
    ):
        parser.parse("use calculator")


def test_parser_rejects_non_object_json():
    parser = ToolDecisionParser()

    with pytest.raises(
        ValueError,
        match="Brain decision must be a JSON object",
    ):
        parser.parse("[]")


def test_parser_rejects_invalid_action():
    parser = ToolDecisionParser()

    with pytest.raises(
        ValueError,
        match="action must be 'tool' or 'response'",
    ):
        parser.parse('{"action":"execute"}')


def test_parser_requires_tool_name():
    parser = ToolDecisionParser()

    with pytest.raises(
        ValueError,
        match="requires a tool name",
    ):
        parser.parse('{"action":"tool"}')


def test_parser_rejects_non_object_arguments():
    parser = ToolDecisionParser()

    with pytest.raises(
        ValueError,
        match="Tool arguments must be an object",
    ):
        parser.parse(
            '{"action":"tool","tool":"calculator","arguments":"2 + 2"}'
        )
