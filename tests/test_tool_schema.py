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


def test_tool_schema_rejects_invalid_string_type():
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

    assert schema.validate({"value": 123}) == [
        "Invalid type for argument: value; expected string"
    ]


def test_tool_schema_rejects_invalid_integer_type():
    schema = ToolSchema(
        name="test",
        description="Test tool",
        parameters=(
            ToolParameter(
                name="value",
                type="integer",
            ),
        ),
    )

    assert schema.validate({"value": "123"}) == [
        "Invalid type for argument: value; expected integer"
    ]


def test_tool_schema_accepts_integer():
    schema = ToolSchema(
        name="test",
        description="Test tool",
        parameters=(
            ToolParameter(
                name="value",
                type="integer",
            ),
        ),
    )

    assert schema.validate({"value": 123}) == []


def test_tool_schema_rejects_boolean_as_integer():
    schema = ToolSchema(
        name="test",
        description="Test tool",
        parameters=(
            ToolParameter(
                name="value",
                type="integer",
            ),
        ),
    )

    assert schema.validate({"value": True}) == [
        "Invalid type for argument: value; expected integer"
    ]


def test_tool_schema_accepts_number():
    schema = ToolSchema(
        name="test",
        description="Test tool",
        parameters=(
            ToolParameter(
                name="value",
                type="number",
            ),
        ),
    )

    assert schema.validate({"value": 12.5}) == []


def test_tool_schema_accepts_integer_as_number():
    schema = ToolSchema(
        name="test",
        description="Test tool",
        parameters=(
            ToolParameter(
                name="value",
                type="number",
            ),
        ),
    )

    assert schema.validate({"value": 12}) == []


def test_tool_schema_accepts_boolean():
    schema = ToolSchema(
        name="test",
        description="Test tool",
        parameters=(
            ToolParameter(
                name="value",
                type="boolean",
            ),
        ),
    )

    assert schema.validate({"value": True}) == []


def test_tool_schema_rejects_invalid_boolean_type():
    schema = ToolSchema(
        name="test",
        description="Test tool",
        parameters=(
            ToolParameter(
                name="value",
                type="boolean",
            ),
        ),
    )

    assert schema.validate({"value": "true"}) == [
        "Invalid type for argument: value; expected boolean"
    ]


def test_calculator_exposes_schema():
    schema = CalculatorTool().schema

    assert schema.name == "calculator"
    assert schema.description == "Performs basic arithmetic calculations."
    assert len(schema.parameters) == 1
    assert schema.parameters[0].name == "expression"
    assert schema.parameters[0].required is True
