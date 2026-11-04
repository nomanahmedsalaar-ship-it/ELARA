from elara.execution import (
    ExecutionAttempt,
    ExecutionGoal,
    ExecutionOutcome,
    ExecutionPlan,
    ExecutionState,
    ExecutionStatus,
    ExecutionStep,
)
from elara.tools.base import ToolResult


def make_plan():
    return ExecutionPlan(
        goal=ExecutionGoal(
            description="Calculate 2 + 2",
        ),
        steps=(
            ExecutionStep(
                id="calculate",
                description="Calculate",
                tool_name="calculator",
                arguments=(("expression", "2 + 2"),),
            ),
        ),
    )


def make_outcome():
    result = ToolResult(
        success=True,
        output="4",
    )

    return ExecutionOutcome.from_execution(
        ExecutionState(
            status=ExecutionStatus.COMPLETED,
            completed_steps=("calculate",),
        ),
        (result,),
    )


def test_execution_attempt_rejects_negative_number():
    try:
        ExecutionAttempt(
            number=-1,
            plan=make_plan(),
            outcome=make_outcome(),
        )
    except ValueError as exc:
        assert str(exc) == "Execution attempt number cannot be negative"
    else:
        raise AssertionError("Expected ValueError")


def test_execution_attempt_exposes_outcome_results():
    outcome = make_outcome()

    attempt = ExecutionAttempt(
        number=0,
        plan=make_plan(),
        outcome=outcome,
    )

    assert attempt.results == outcome.step_results
