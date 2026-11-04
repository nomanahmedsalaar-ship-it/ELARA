from elara.execution.goal import ExecutionGoal
from elara.execution.plan import ExecutionPlan, ExecutionStep


def test_execution_step_requires_id_and_description() -> None:
    step = ExecutionStep(
        id="step-1",
        description="Calculate the result",
    )

    assert step.id == "step-1"
    assert step.description == "Calculate the result"
    assert step.depends_on == ()


def test_execution_plan_contains_goal_and_steps() -> None:
    goal = ExecutionGoal(
        "Calculate 2 + 2",
        success_criteria=("result is 4",),
    )

    step = ExecutionStep(
        id="step-1",
        description="Calculate 2 + 2",
    )

    plan = ExecutionPlan(
        goal=goal,
        steps=(step,),
    )

    assert plan.goal == goal
    assert plan.steps == (step,)


def test_execution_plan_supports_step_dependencies() -> None:
    goal = ExecutionGoal("Complete task")

    first = ExecutionStep(
        id="step-1",
        description="First step",
    )

    second = ExecutionStep(
        id="step-2",
        description="Second step",
        depends_on=("step-1",),
    )

    plan = ExecutionPlan(
        goal=goal,
        steps=(first, second),
    )

    assert plan.steps[1].depends_on == ("step-1",)


def test_execution_plan_rejects_duplicate_step_ids() -> None:
    goal = ExecutionGoal("Complete task")

    first = ExecutionStep("step-1", "First step")
    duplicate = ExecutionStep("step-1", "Duplicate step")

    try:
        ExecutionPlan(goal=goal, steps=(first, duplicate))
    except ValueError as exc:
        assert str(exc) == "Execution step ids must be unique"
    else:
        raise AssertionError("Expected ValueError")


def test_execution_plan_rejects_unknown_dependencies() -> None:
    goal = ExecutionGoal("Complete task")

    step = ExecutionStep(
        id="step-1",
        description="First step",
        depends_on=("missing",),
    )

    try:
        ExecutionPlan(goal=goal, steps=(step,))
    except ValueError as exc:
        assert "unknown step ids" in str(exc)
        assert "missing" in str(exc)
    else:
        raise AssertionError("Expected ValueError")
