from elara.core import ElaraCore
from elara.tools import ToolRegistry


def test_core_exposes_default_tool_catalog(tmp_path):
    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
    )

    tools = core.list_tools()

    assert len(tools) == 1
    assert tools[0]["name"] == "calculator"


def test_core_catalog_contains_calculator_schema(tmp_path):
    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
    )

    tools = core.list_tools()

    calculator = tools[0]

    assert calculator["description"] == (
        "Performs basic arithmetic calculations."
    )
    assert calculator["parameters"][0]["name"] == "expression"
    assert calculator["parameters"][0]["type"] == "string"
    assert calculator["parameters"][0]["required"] is True


def test_core_custom_registry_is_reflected_in_catalog(tmp_path):
    registry = ToolRegistry()

    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
        tool_registry=registry,
    )

    assert core.list_tools() == []
