from elara.tools import (
    CalculatorTool,
    ToolParameter,
    ToolSchema,
)


def test_tool_schema_validates_required_argument():
    schema = ToolSchema(
        name="test",
        description="Test tool",
        parameters=(
            ToolParameter(
                name="value",
                type="string",
                required=True,
            ),
        ),
    )

    errors = schema.validate({})

    assert errors == ["Missing required argument: value"]


def test_tool_schema_rejects_unknown_argument():
    schema = ToolSchema(
        name="test",
        description="Test tool",
    )

    errors = schema.validate({"unknown": "value"})

    assert errors == ["Unknown argument: unknown"]


def test_tool_schema_accepts_valid_arguments():
    schema = ToolSchema(
        name="test",
        description="Test tool",
        parameters=(
            ToolParameter(
                name="value",
                type="string",
            ),
        ),
    )

    assert schema.validate({"value": "hello"}) == []


def test_calculator_exposes_schema():
    schema = CalculatorTool().schema

    assert schema.name == "calculator"
    assert schema.description == "Performs basic arithmetic calculations."
    assert len(schema.parameters) == 1
    assert schema.parameters[0].name == "expression"
    assert schema.parameters[0].required is True
