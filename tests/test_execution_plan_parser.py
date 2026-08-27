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
