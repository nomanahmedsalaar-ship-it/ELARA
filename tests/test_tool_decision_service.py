import pytest

from elara.brain import BrainResponse
from elara.tools import (
    CalculatorTool,
    OllamaDecisionAdapter,
    ToolDecision,
    ToolDecisionRunner,
    ToolDecisionService,
    ToolDecisionValidator,
    ToolExecutor,
    ToolRegistry,
)


def make_service() -> ToolDecisionService:
    registry = ToolRegistry()
    registry.register(CalculatorTool())

    validator = ToolDecisionValidator(registry)
    executor = ToolExecutor(registry)
    runner = ToolDecisionRunner(
        validator=validator,
        executor=executor,
    )
    adapter = OllamaDecisionAdapter()

    return ToolDecisionService(
        adapter=adapter,
        runner=runner,
    )


def test_service_handles_ollama_tool_response():
    service = make_service()

    response = BrainResponse(
        content=(
            '{"action":"tool",'
            '"tool":"calculator",'
            '"arguments":{"expression":"7 * 8"}}'
        ),
        provider="ollama",
    )

    result = service.handle(response)

    assert result is not None
    assert result.success is True
    assert result.output == "56"


def test_service_handles_response_decision():
    service = make_service()

    response = BrainResponse(
        content='{"action":"response","message":"Done"}',
        provider="ollama",
    )

    result = service.handle(response)

    assert result is None


def test_service_rejects_unknown_tool():
    service = make_service()

    response = BrainResponse(
        content=(
            '{"action":"tool",'
            '"tool":"unknown",'
            '"arguments":{}}'
        ),
        provider="ollama",
    )

    result = service.handle(response)

    assert result is not None
    assert result.success is False
    assert result.error == "Unknown tool: unknown"


def test_service_rejects_invalid_arguments():
    service = make_service()

    response = BrainResponse(
        content=(
            '{"action":"tool",'
            '"tool":"calculator",'
            '"arguments":{"wrong":"value"}}'
        ),
        provider="ollama",
    )

    result = service.handle(response)

    assert result is not None
    assert result.success is False
    assert "Missing required argument: expression" in result.error
    assert "Unknown argument: wrong" in result.error


def test_service_propagates_malformed_brain_response():
    service = make_service()

    response = BrainResponse(
        content="not json",
        provider="ollama",
    )

    with pytest.raises(ValueError, match="valid JSON"):
        service.handle(response)


def test_service_can_run_parsed_decision():
    service = make_service()

    decision = ToolDecision(
        action="tool",
        tool_name="calculator",
        arguments={"expression": "100 / 4"},
    )

    result = service.run_decision(decision)

    assert result is not None
    assert result.success is True
    assert result.output == "25.0"

def test_service_rejects_invalid_decision_action():
    service = make_service()

    decision = ToolDecision(
        action="invalid",
    )

    result = service.run_decision(decision)

    assert result is not None
    assert result.success is False
    assert result.error == "Invalid decision action"
