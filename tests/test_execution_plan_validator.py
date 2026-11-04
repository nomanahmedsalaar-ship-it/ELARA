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


def test_validator_rejects_dependency_cycle():
    plan = ExecutionPlan(
        goal=make_goal(),
        steps=(
            ExecutionStep(
                id="step-a",
                description="Step A",
                tool_name="calculator",
                depends_on=("step-b",),
            ),
            ExecutionStep(
                id="step-b",
                description="Step B",
                tool_name="calculator",
                depends_on=("step-a",),
            ),
        ),
    )

    validator = ExecutionPlanValidator()

    assert validator.validate(plan) == [
        "Execution plan contains a dependency cycle"
    ]


def test_validator_rejects_long_dependency_cycle():
    plan = ExecutionPlan(
        goal=make_goal(),
        steps=(
            ExecutionStep(
                id="step-a",
                description="Step A",
                tool_name="calculator",
                depends_on=("step-c",),
            ),
            ExecutionStep(
                id="step-b",
                description="Step B",
                tool_name="calculator",
                depends_on=("step-a",),
            ),
            ExecutionStep(
                id="step-c",
                description="Step C",
                tool_name="calculator",
                depends_on=("step-b",),
            ),
        ),
    )

    validator = ExecutionPlanValidator()

    assert validator.validate(plan) == [
        "Execution plan contains a dependency cycle"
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


def test_validator_rejects_unknown_result_reference():
    plan = ExecutionPlan(
        goal=make_goal(),
        steps=(
            ExecutionStep(
                id="step",
                description="Unknown result",
                tool_name="calculator",
                arguments=(("expression", {"$result": "missing"}),),
            ),
        ),
    )

    assert ExecutionPlanValidator().validate(plan) == [
        "Execution step references unknown result step id: missing"
    ]


def test_validator_rejects_result_reference_without_dependency():
    plan = ExecutionPlan(
        goal=make_goal(),
        steps=(
            ExecutionStep(
                id="first",
                description="First",
                tool_name="calculator",
            ),
            ExecutionStep(
                id="second",
                description="Second",
                tool_name="calculator",
                arguments=(("expression", {"$result": "first"}),),
            ),
        ),
    )

    assert ExecutionPlanValidator().validate(plan) == [
        "Execution step result reference must depend on: first"
    ]


def test_validator_rejects_malformed_result_reference():
    plan = ExecutionPlan(
        goal=make_goal(),
        steps=(
            ExecutionStep(
                id="step",
                description="Malformed result",
                tool_name="calculator",
                arguments=(("expression", {"$result": 42}),),
            ),
        ),
    )

    assert ExecutionPlanValidator().validate(plan) == [
        "Execution step result reference must contain a step id: step"
    ]

def test_validator_rejects_duplicate_step_ids():
    plan = object.__new__(ExecutionPlan)
    object.__setattr__(plan, "goal", make_goal())
    object.__setattr__(
        plan,
        "steps",
        (
            ExecutionStep(
                id="calculate",
                description="First",
                tool_name="calculator",
            ),
            ExecutionStep(
                id="calculate",
                description="Second",
                tool_name="calculator",
            ),
        ),
    )

    assert ExecutionPlanValidator().validate(plan) == [
        "Execution step ids must be unique"
    ]


def test_validator_reports_multiple_errors():
    plan = object.__new__(ExecutionPlan)
    object.__setattr__(plan, "goal", make_goal())
    object.__setattr__(
        plan,
        "steps",
        (
            ExecutionStep(
                id="step",
                description="Invalid",
                depends_on=("missing",),
                arguments=(("expression", {"$result": "unknown"}),),
            ),
        ),
    )

    assert ExecutionPlanValidator().validate(plan) == [
        "Execution step has no tool: step",
        "Step depends on unknown step ids: missing",
        "Execution step references unknown result step id: unknown",
    ]


def test_validator_rejects_nested_unknown_result_reference():
    plan = ExecutionPlan(
        goal=make_goal(),
        steps=(
            ExecutionStep(
                id="step",
                description="Nested reference",
                tool_name="calculator",
                arguments=(
                    ("payload", {"outer": [{"value": {"$result": "missing"}}]}),
                ),
            ),
        ),
    )

    assert ExecutionPlanValidator().validate(plan) == [
        "Execution step references unknown result step id: missing"
    ]


def test_validator_rejects_result_reference_with_extra_keys():
    plan = ExecutionPlan(
        goal=make_goal(),
        steps=(
            ExecutionStep(
                id="step",
                description="Malformed reference",
                tool_name="calculator",
                arguments=(("expression", {"$result": "first", "extra": True}),),
            ),
        ),
    )

    assert ExecutionPlanValidator().validate(plan) == [
        "Execution step result reference must contain a step id: step"
    ]


def test_validator_rejects_empty_result_reference():
    plan = ExecutionPlan(
        goal=make_goal(),
        steps=(
            ExecutionStep(
                id="step",
                description="Empty reference",
                tool_name="calculator",
                arguments=(("expression", {"$result": "   "}),),
            ),
        ),
    )

    assert ExecutionPlanValidator().validate(plan) == [
        "Execution step result reference must contain a step id: step"
    ]


def test_validator_rejects_duplicate_dependencies():
    plan = ExecutionPlan(
        goal=make_goal(),
        steps=(
            ExecutionStep(
                id="first",
                description="First",
                tool_name="calculator",
            ),
            ExecutionStep(
                id="second",
                description="Second",
                tool_name="calculator",
                depends_on=("first", "first"),
            ),
        ),
    )

    assert ExecutionPlanValidator().validate(plan) == []

