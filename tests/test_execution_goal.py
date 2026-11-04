from elara.execution.goal import ExecutionGoal


def test_execution_goal_requires_description() -> None:
    goal = ExecutionGoal("Calculate 2 + 2")

    assert goal.description == "Calculate 2 + 2"
    assert goal.success_criteria == ()


def test_execution_goal_supports_success_criteria() -> None:
    goal = ExecutionGoal(
        "Calculate 2 + 2",
        success_criteria=("result is 4",),
    )

    assert goal.description == "Calculate 2 + 2"
    assert goal.success_criteria == ("result is 4",)


def test_execution_goal_rejects_empty_description() -> None:
    try:
        ExecutionGoal("   ")
    except ValueError as exc:
        assert str(exc) == "Goal description cannot be empty"
    else:
        raise AssertionError("Expected ValueError")


def test_execution_goal_rejects_empty_success_criteria() -> None:
    try:
        ExecutionGoal(
            "Calculate 2 + 2",
            success_criteria=("   ",),
        )
    except ValueError as exc:
        assert str(exc) == "Success criteria cannot contain empty values"
    else:
        raise AssertionError("Expected ValueError")
