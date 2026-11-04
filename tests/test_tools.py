import pytest

from elara.tools import Tool, ToolRegistry, ToolResult


class DummyTool(Tool):
    name = "dummy"
    description = "Test tool"

    def execute(self, **arguments):
        return ToolResult(
            success=True,
            output="dummy result",
        )


def test_tool_registry_register_and_get():
    registry = ToolRegistry()
    tool = DummyTool()

    registry.register(tool)

    assert registry.get("dummy") is tool


def test_tool_registry_lists_tools():
    registry = ToolRegistry()
    registry.register(DummyTool())

    tools = registry.list()

    assert len(tools) == 1
    assert tools[0].name == "dummy"


def test_tool_registry_rejects_duplicate_tools():
    registry = ToolRegistry()
    registry.register(DummyTool())

    with pytest.raises(ValueError, match="already registered"):
        registry.register(DummyTool())


def test_tool_requires_name():
    class InvalidTool(Tool):
        name = ""

    registry = ToolRegistry()

    with pytest.raises(ValueError, match="Tool name cannot be empty"):
        registry.register(InvalidTool())
