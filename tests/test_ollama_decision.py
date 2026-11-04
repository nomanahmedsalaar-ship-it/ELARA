import pytest

from elara.brain import BrainResponse
from elara.tools import OllamaDecisionAdapter


def test_ollama_adapter_parses_tool_response():
    adapter = OllamaDecisionAdapter()

    response = BrainResponse(
        content=(
            '{"action":"tool",'
            '"tool":"calculator",'
            '"arguments":{"expression":"12 * 3"}}'
        ),
        provider="ollama",
    )

    decision = adapter.parse(response)

    assert decision.is_tool_call is True
    assert decision.tool_name == "calculator"
    assert decision.arguments == {"expression": "12 * 3"}


def test_ollama_adapter_parses_response():
    adapter = OllamaDecisionAdapter()

    response = BrainResponse(
        content='{"action":"response","message":"Done"}',
        provider="ollama",
    )

    decision = adapter.parse(response)

    assert decision.is_response is True


def test_ollama_adapter_rejects_invalid_response():
    adapter = OllamaDecisionAdapter()

    response = BrainResponse(
        content="not json",
        provider="ollama",
    )

    with pytest.raises(
        ValueError,
        match="valid JSON",
    ):
        adapter.parse(response)


def test_ollama_adapter_rejects_empty_response():
    adapter = OllamaDecisionAdapter()

    response = BrainResponse(
        content="",
        provider="ollama",
    )

    with pytest.raises(
        ValueError,
        match="cannot be empty",
    ):
        adapter.parse(response)

def test_ollama_adapter_parses_fenced_tool_response():
    adapter = OllamaDecisionAdapter()

    response = BrainResponse(
        content=(
            '```json\n'
            '{"action":"tool","tool":"calculator",'
            '"arguments":{"expression":"9 * 9"}}\n'
            '```'
        ),
        provider="ollama",
    )

    decision = adapter.parse(response)

    assert decision.is_tool_call is True
    assert decision.tool_name == "calculator"
    assert decision.arguments == {"expression": "9 * 9"}
