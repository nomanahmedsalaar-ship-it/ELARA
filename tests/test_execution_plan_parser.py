import pytest

from elara.execution import (
    ExecutionGoal,
    ExecutionPlanParser,
)


def make_goal():
    return ExecutionGoal(
        description="Calculate 2 + 2",
    )


def test_parser_accepts_valid_plan():
    content = """
    {
      "steps": [
        {
          "id": "calculate",
          "description": "Calculate 2 + 2",
          "tool": "calculator",
          "arguments": {
            "expression": "2 + 2"
          },
          "depends_on": []
        }
      ]
    }
    """

    plan = ExecutionPlanParser().parse(
        content,
        make_goal(),
    )

    assert plan.goal == make_goal()
    assert len(plan.steps) == 1
    assert plan.steps[0].id == "calculate"
    assert plan.steps[0].tool_name == "calculator"
    assert dict(plan.steps[0].arguments) == {
        "expression": "2 + 2",
    }


def test_parser_accepts_multiple_steps():
    content = """
    {
      "steps": [
        {
          "id": "first",
          "description": "First",
          "tool": "calculator",
          "arguments": {"expression": "2 + 2"},
          "depends_on": []
        },
        {
          "id": "second",
          "description": "Second",
          "tool": "calculator",
          "arguments": {"expression": "10 + 5"},
          "depends_on": ["first"]
        }
      ]
    }
    """

    plan = ExecutionPlanParser().parse(
        content,
        make_goal(),
    )

    assert [step.id for step in plan.steps] == [
        "first",
        "second",
    ]
    assert plan.steps[1].depends_on == ("first",)


def test_parser_accepts_json_code_fence():
    content = """```json
{"steps": [
  {
    "id": "calculate",
    "description": "Calculate",
    "tool": "calculator",
    "arguments": {"expression": "2 + 2"},
    "depends_on": []
  }
]}
```"""

    plan = ExecutionPlanParser().parse(
        content,
        make_goal(),
    )

    assert plan.steps[0].id == "calculate"


def test_parser_rejects_empty_content():
    with pytest.raises(
        ValueError,
        match="cannot be empty",
    ):
        ExecutionPlanParser().parse(
            "   ",
            make_goal(),
        )


def test_parser_rejects_invalid_json():
    with pytest.raises(
        ValueError,
        match="valid JSON",
    ):
        ExecutionPlanParser().parse(
            "not json",
            make_goal(),
        )


def test_parser_rejects_missing_steps():
    with pytest.raises(
        ValueError,
        match="steps array",
    ):
        ExecutionPlanParser().parse(
            "{}",
            make_goal(),
        )


def test_parser_rejects_invalid_step():
    content = """
    {
      "steps": [
        "invalid"
      ]
    }
    """

    with pytest.raises(
        ValueError,
        match="must be a JSON object",
    ):
        ExecutionPlanParser().parse(
            content,
            make_goal(),
        )
def test_parser_rejects_missing_step_id():
    content = """
    {
      "steps": [
        {
          "description": "Calculate",
          "tool": "calculator",
          "arguments": {"expression": "2 + 2"}
        }
      ]
    }
    """

    with pytest.raises(
        ValueError,
        match="requires a non-empty id",
    ):
        ExecutionPlanParser().parse(content, make_goal())


def test_parser_rejects_empty_step_id():
    content = """
    {
      "steps": [
        {
          "id": "   ",
          "description": "Calculate",
          "tool": "calculator",
          "arguments": {"expression": "2 + 2"}
        }
      ]
    }
    """

    with pytest.raises(
        ValueError,
        match="requires a non-empty id",
    ):
        ExecutionPlanParser().parse(content, make_goal())


def test_parser_rejects_empty_description():
    content = """
    {
      "steps": [
        {
          "id": "calculate",
          "description": "   ",
          "tool": "calculator"
        }
      ]
    }
    """

    with pytest.raises(
        ValueError,
        match="requires a non-empty description",
    ):
        ExecutionPlanParser().parse(content, make_goal())


def test_parser_rejects_invalid_arguments():
    content = """
    {
      "steps": [
        {
          "id": "calculate",
          "description": "Calculate",
          "tool": "calculator",
          "arguments": "2 + 2"
        }
      ]
    }
    """

    with pytest.raises(
        ValueError,
        match="arguments must be an object",
    ):
        ExecutionPlanParser().parse(content, make_goal())


def test_parser_rejects_invalid_dependencies():
    content = """
    {
      "steps": [
        {
          "id": "calculate",
          "description": "Calculate",
          "tool": "calculator",
          "arguments": {"expression": "2 + 2"},
          "depends_on": "first"
        }
      ]
    }
    """

    with pytest.raises(
        ValueError,
        match="depends_on must be an array",
    ):
        ExecutionPlanParser().parse(content, make_goal())


def test_parser_rejects_blank_dependency():
    content = """
    {
      "steps": [
        {
          "id": "calculate",
          "description": "Calculate",
          "tool": "calculator",
          "arguments": {"expression": "2 + 2"},
          "depends_on": ["   "]
        }
      ]
    }
    """

    with pytest.raises(
        ValueError,
        match="invalid dependencies",
    ):
        ExecutionPlanParser().parse(content, make_goal())


def test_parser_rejects_invalid_tool():
    content = """
    {
      "steps": [
        {
          "id": "calculate",
          "description": "Calculate",
          "tool": 123,
          "arguments": {"expression": "2 + 2"}
        }
      ]
    }
    """

    with pytest.raises(
        ValueError,
        match="has an invalid tool",
    ):
        ExecutionPlanParser().parse(content, make_goal())
def test_parser_rejects_duplicate_step_ids():
    content = """
    {
      "steps": [
        {
          "id": "calculate",
          "description": "First calculation",
          "tool": "calculator",
          "arguments": {"expression": "2 + 2"},
          "depends_on": []
        },
        {
          "id": "calculate",
          "description": "Second calculation",
          "tool": "calculator",
          "arguments": {"expression": "3 + 3"},
          "depends_on": []
        }
      ]
    }
    """

    with pytest.raises(
        ValueError,
        match="Execution step ids must be unique",
    ):
        ExecutionPlanParser().parse(content, make_goal())

