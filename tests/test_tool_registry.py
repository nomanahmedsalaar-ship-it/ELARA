from elara.tools import CalculatorTool, ToolRegistry


def test_registry_registers_and_gets_tool():
    registry = ToolRegistry()
    tool = CalculatorTool()

    registry.register(tool)

    assert registry.get("calculator") is tool


def test_registry_list_returns_registered_tools():
    registry = ToolRegistry()
    tool = CalculatorTool()

    registry.register(tool)

    assert registry.list() == [tool]


def test_registry_returns_none_for_unknown_tool():
    registry = ToolRegistry()

    assert registry.get("does_not_exist") is None


def test_registry_rejects_empty_tool_name():
    class NamelessTool:
        name = ""

    registry = ToolRegistry()

    try:
        registry.register(NamelessTool())
    except ValueError as exc:
        assert str(exc) == "Tool name cannot be empty"
    else:
        raise AssertionError("Expected ValueError")


def test_registry_rejects_duplicate_tool_name():
    registry = ToolRegistry()

    registry.register(CalculatorTool())

    try:
        registry.register(CalculatorTool())
    except ValueError as exc:
        assert str(exc) == "Tool already registered: calculator"
    else:
        raise AssertionError("Expected ValueError")
