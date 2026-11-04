from elara.core import ElaraCore
from elara.tools import ToolDecision, ToolRegistry


def test_core_runs_valid_tool_decision(tmp_path):
    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
    )

    result = core.run_tool_decision(
        ToolDecision(
            action="tool",
            tool_name="calculator",
            arguments={"expression": "9 * 9"},
        )
    )

    assert result is not None
    assert result.success is True
    assert result.output == "81"


def test_core_rejects_invalid_tool_decision(tmp_path):
    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
    )

    result = core.run_tool_decision(
        ToolDecision(
            action="tool",
            tool_name="unknown",
            arguments={},
        )
    )

    assert result is not None
    assert result.success is False
    assert result.error == "Unknown tool: unknown"


def test_core_does_not_execute_response_decision(tmp_path):
    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
    )

    result = core.run_tool_decision(
        ToolDecision(action="response")
    )

    assert result is None


def test_core_custom_registry_controls_decision_execution(tmp_path):
    registry = ToolRegistry()

    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
        tool_registry=registry,
    )

    result = core.run_tool_decision(
        ToolDecision(
            action="tool",
            tool_name="calculator",
            arguments={"expression": "1 + 1"},
        )
    )

    assert result is not None
    assert result.success is False
    assert result.error == "Unknown tool: calculator"
