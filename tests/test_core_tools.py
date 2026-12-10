from elara.core import ElaraCore
from elara.tools import ToolRegistry


def test_core_has_default_calculator_tool(tmp_path):
    core = ElaraCore(memory_path=tmp_path / "memory.json")

    result = core.execute_tool(
        "calculator",
        {"expression": "6 * 7"},
    )

    assert result.success is True
    assert result.output == "42"


def test_core_has_default_terminal_tool(tmp_path):
    import sys

    core = ElaraCore(memory_path=tmp_path / "memory.json")
    cmd = "Get-Date" if sys.platform == "win32" else "date"
    result = core.execute_tool("terminal", {"command": cmd})

    assert result.success is False
    assert "CONTROLLED_ACTION_BLOCKED" in result.error
    assert "no controlled action was executed" in result.error


def test_core_accepts_custom_tool_registry(tmp_path):
    registry = ToolRegistry()
    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
        tool_registry=registry,
    )

    result = core.execute_tool(
        "calculator",
        {"expression": "6 * 7"},
    )

    assert result.success is False
    assert result.error == "Unknown tool: calculator"


def test_core_handles_unknown_tool(tmp_path):
    core = ElaraCore(memory_path=tmp_path / "memory.json")

    result = core.execute_tool("unknown_tool")

    assert result.success is False
    assert result.error == "Unknown tool: unknown_tool"
