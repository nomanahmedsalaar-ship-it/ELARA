from elara.execution import ExecutionContext
from elara.tools.base import ToolResult


def test_execution_context_records_result():
    context = ExecutionContext()

    result = ToolResult(
        success=True,
        output="42",
    )

    context.record("step1", result)

    assert context.get("step1") == result
    assert context.require("step1") == result


def test_execution_context_returns_none_for_unknown_step():
    context = ExecutionContext()

    assert context.get("missing") is None


def test_execution_context_requires_existing_result():
    context = ExecutionContext()

    try:
        context.require("missing")
    except KeyError as exc:
        assert exc.args[0] == "No execution result found for step: missing"
    else:
        raise AssertionError("Expected KeyError")


def test_execution_context_rejects_empty_step_id():
    context = ExecutionContext()

    try:
        context.record(
            "   ",
            ToolResult(success=True, output="42"),
        )
    except ValueError as exc:
        assert str(exc) == "Step id cannot be empty"
    else:
        raise AssertionError("Expected ValueError")


def test_execution_context_resolves_result_reference():
    context = ExecutionContext()
    context.record("first", ToolResult(success=True, output="42"))

    assert context.resolve({"$result": "first"}) == "42"


def test_execution_context_resolves_nested_result_references():
    context = ExecutionContext()
    context.record("first", ToolResult(success=True, output="42"))

    value = {
        "expression": {"$result": "first"},
        "items": [{"$result": "first"}],
    }

    assert context.resolve(value) == {
        "expression": "42",
        "items": ["42"],
    }
