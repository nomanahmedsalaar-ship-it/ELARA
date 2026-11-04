from elara.brain import BrainResponse
from elara.core import ElaraCore
from elara.tools import ToolDecisionService


def test_core_handles_brain_tool_response(tmp_path):
    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
    )

    response = BrainResponse(
        content=(
            '{"action":"tool",'
            '"tool":"calculator",'
            '"arguments":{"expression":"6 * 7"}}'
        ),
        provider="ollama",
    )

    result = core.handle_brain_response(response)

    assert result is not None
    assert result.success is True
    assert result.output == "42"


def test_core_handles_brain_response_decision(tmp_path):
    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
    )

    response = BrainResponse(
        content='{"action":"response","message":"Done"}',
        provider="ollama",
    )

    result = core.handle_brain_response(response)

    assert result is None


def test_core_rejects_invalid_brain_tool_decision(tmp_path):
    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
    )

    response = BrainResponse(
        content=(
            '{"action":"tool",'
            '"tool":"calculator",'
            '"arguments":{"invalid":"value"}}'
        ),
        provider="ollama",
    )

    result = core.handle_brain_response(response)

    assert result is not None
    assert result.success is False
    assert "Missing required argument: expression" in result.error


def test_core_accepts_injected_tool_decision_service(tmp_path):
    class FakeService:
        def handle(self, response):
            return None

        def run_decision(self, decision):
            return None

    service = FakeService()

    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
        tool_decision_service=service,
    )

    assert core.tool_decision_service is service
