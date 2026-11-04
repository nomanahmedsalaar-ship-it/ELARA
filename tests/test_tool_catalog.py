from elara.tools import (
    CalculatorTool,
    ToolCatalog,
    ToolRegistry,
)


def make_registry() -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(CalculatorTool())
    return registry


def test_catalog_returns_tool_schemas():
    catalog = ToolCatalog(make_registry())

    schemas = catalog.schemas()

    assert len(schemas) == 1
    assert schemas[0].name == "calculator"


def test_catalog_describes_calculator():
    catalog = ToolCatalog(make_registry())

    description = catalog.describe()

    assert description == [
        {
            "name": "calculator",
            "description": "Performs basic arithmetic calculations.",
            "parameters": [
                {
                    "name": "expression",
                    "type": "string",
                    "description": "Arithmetic expression to calculate.",
                    "required": True,
                }
            ],
        }
    ]


def test_empty_catalog_is_supported():
    catalog = ToolCatalog(ToolRegistry())

    assert catalog.schemas() == []
    assert catalog.describe() == []
