from elara.execution import (
    ExecutionGoal,
    ExecutionOutcome,
    ExecutionState,
    ExecutionStatus,
    ExecutionVerifier,
)
from elara.tools.base import ToolResult


def test_verifier_accepts_completed_execution_without_criteria():
    goal = ExecutionGoal(
        description="Calculate 6 * 7",
    )

    outcome = ExecutionOutcome.from_execution(
        ExecutionState(
            status=ExecutionStatus.COMPLETED,
            completed_steps=("calculate",),
        ),
        (
            ToolResult(
                success=True,
                output="42",
            ),
        ),
    )

    result = ExecutionVerifier().verify(goal, outcome)

    assert result.verified is True
    assert result.reason is None


def test_verifier_rejects_failed_execution():
    goal = ExecutionGoal(
        description="Calculate 6 * 7",
    )

    outcome = ExecutionOutcome.from_execution(
        ExecutionState(
            status=ExecutionStatus.FAILED,
            current_step_id="calculate",
            error="calculator failed",
        ),
        (
            ToolResult(
                success=False,
                output="",
                error="calculator failed",
            ),
        ),
    )

    result = ExecutionVerifier().verify(goal, outcome)

    assert result.verified is False
    assert "failed" in result.reason.lower()


def test_verifier_accepts_matching_output_criterion():
    goal = ExecutionGoal(
        description="Calculate 6 * 7",
        success_criteria=("output contains 42",),
    )

    outcome = ExecutionOutcome.from_execution(
        ExecutionState(
            status=ExecutionStatus.COMPLETED,
            completed_steps=("calculate",),
        ),
        (
            ToolResult(
                success=True,
                output="42",
            ),
        ),
    )

    result = ExecutionVerifier().verify(goal, outcome)

    assert result.verified is True


def test_verifier_rejects_unsatisfied_output_criterion():
    goal = ExecutionGoal(
        description="Calculate 6 * 7",
        success_criteria=("output contains 100",),
    )

    outcome = ExecutionOutcome.from_execution(
        ExecutionState(
            status=ExecutionStatus.COMPLETED,
            completed_steps=("calculate",),
        ),
        (
            ToolResult(
                success=True,
                output="42",
            ),
        ),
    )

    result = ExecutionVerifier().verify(goal, outcome)

    assert result.verified is False
    assert "100" in result.reason


def test_verifier_requires_all_success_criteria():
    goal = ExecutionGoal(
        description="Calculate 6 * 7",
        success_criteria=(
            "output contains 42",
            "output contains 100",
        ),
    )

    outcome = ExecutionOutcome.from_execution(
        ExecutionState(
            status=ExecutionStatus.COMPLETED,
            completed_steps=("calculate",),
        ),
        (
            ToolResult(
                success=True,
                output="42",
            ),
        ),
    )

    result = ExecutionVerifier().verify(goal, outcome)

    assert result.verified is False
    assert "100" in result.reason



