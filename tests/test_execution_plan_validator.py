from elara.execution import ExecutionGoal, ExecutionPlan, ExecutionStep
from elara.execution.plan_validator import ExecutionPlanValidator


def make_goal():
    return ExecutionGoal(description="Calculate 2 + 2")


def test_validator_accepts_valid_plan():
    plan = ExecutionPlan(
        goal=make_goal(),
        steps=(
            ExecutionStep(
                id="calculate",
                description="Calculate",
                tool_name="calculator",
                arguments=(("expression", "2 + 2"),),
            ),
        ),
    )

    validator = ExecutionPlanValidator()

    assert validator.validate(plan) == []


def test_validator_rejects_empty_plan():
    plan = ExecutionPlan(
        goal=make_goal(),
        steps=(),
    )

    validator = ExecutionPlanValidator()

    assert validator.validate(plan) == [
        "Execution plan must contain at least one step"
    ]


def test_validator_rejects_toolless_step():
    plan = ExecutionPlan(
        goal=make_goal(),
        steps=(
            ExecutionStep(
                id="step",
                description="No tool",
            ),
        ),
    )

    validator = ExecutionPlanValidator()

    assert validator.validate(plan) == [
        "Execution step has no tool: step"
    ]


def test_validator_rejects_self_dependency():
    plan = ExecutionPlan(
        goal=make_goal(),
        steps=(
            ExecutionStep(
                id="step",
                description="Self dependency",
                tool_name="calculator",
                depends_on=("step",),
            ),
        ),
    )

    validator = ExecutionPlanValidator()

    assert validator.validate(plan) == [
        "Execution step cannot depend on itself: step"
    ]


def test_validator_validate_or_raise():
    plan = ExecutionPlan(
        goal=make_goal(),
        steps=(),
    )

    validator = ExecutionPlanValidator()

    try:
        validator.validate_or_raise(plan)
    except ValueError as exc:
        assert str(exc) == "Execution plan must contain at least one step"
    else:
        raise AssertionError("Expected ValueError")
