from elara.execution import ExecutionOutcome, ExecutionState, ExecutionStatus
from elara.tools.base import ToolResult


def test_execution_outcome_success_is_derived_from_completed_status():
    result = ToolResult(success=True, output="42")

    outcome = ExecutionOutcome.from_execution(
        ExecutionState(
            status=ExecutionStatus.COMPLETED,
            completed_steps=("calculate",),
        ),
        (result,),
    )

    assert outcome.success is True
    assert outcome.status == ExecutionStatus.COMPLETED
    assert outcome.completed_steps == ("calculate",)
    assert outcome.current_step_id is None
    assert outcome.error is None
    assert outcome.step_results == (result,)


def test_execution_outcome_failed_execution_contains_error_and_step():
    result = ToolResult(success=False, output="", error="bad input")

    outcome = ExecutionOutcome.from_execution(
        ExecutionState(
            status=ExecutionStatus.FAILED,
            current_step_id="calculate",
            error="bad input",
        ),
        (result,),
    )

    assert outcome.success is False
    assert outcome.status == ExecutionStatus.FAILED
    assert outcome.current_step_id == "calculate"
    assert outcome.error == "bad input"
    assert outcome.step_results == (result,)


def test_execution_outcome_cancellation_is_distinct_from_failure():
    outcome = ExecutionOutcome.from_execution(
        ExecutionState(
            status=ExecutionStatus.CANCELLED,
            current_step_id="second",
            completed_steps=("first",),
        ),
        (),
    )

    assert outcome.success is False
    assert outcome.status == ExecutionStatus.CANCELLED
    assert outcome.current_step_id == "second"
    assert outcome.error is None
    assert outcome.step_results == ()


def test_execution_outcome_supports_empty_results():
    outcome = ExecutionOutcome.from_execution(
        ExecutionState(),
        (),
    )

    assert outcome.success is False
    assert outcome.status == ExecutionStatus.PENDING
    assert outcome.completed_steps == ()
    assert outcome.step_results == ()

def test_execution_outcome_failed_status_is_not_success_even_with_successful_result():
    result = ToolResult(success=True, output="42")

    outcome = ExecutionOutcome.from_execution(
        ExecutionState(
            status=ExecutionStatus.FAILED,
            current_step_id="calculate",
            error="execution failed",
        ),
        (result,),
    )

    assert outcome.success is False


def test_execution_outcome_completed_status_is_success_even_with_failed_result():
    result = ToolResult(
        success=False,
        output="",
        error="tool reported failure",
    )

    outcome = ExecutionOutcome.from_execution(
        ExecutionState(
            status=ExecutionStatus.COMPLETED,
            completed_steps=("calculate",),
        ),
        (result,),
    )

    assert outcome.success is True

