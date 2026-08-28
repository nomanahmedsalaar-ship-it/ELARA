from dataclasses import FrozenInstanceError

from elara.execution import (
    ExecutionFeedback,
    ExecutionOutcome,
    ExecutionState,
    ExecutionStatus,
)
from elara.tools.base import ToolResult


def test_successful_execution_produces_feedback():
    first = ToolResult(success=True, output="4")
    second = ToolResult(success=True, output="15")
    outcome = ExecutionOutcome.from_execution(
        ExecutionState(
            status=ExecutionStatus.COMPLETED,
            completed_steps=("first", "second"),
        ),
        (first, second),
    )

    feedback = outcome.to_feedback()

    assert isinstance(feedback, ExecutionFeedback)
    assert feedback.success is True
    assert feedback.status == ExecutionStatus.COMPLETED
    assert feedback.completed_steps == ("first", "second")
    assert feedback.current_step_id is None
    assert feedback.error is None
    assert feedback.step_results[0].step_id == "first"
    assert feedback.step_results[0].success is True
    assert feedback.step_results[0].output == "4"
    assert feedback.final_output == "15"


def test_failed_execution_produces_feedback():
    failed = ToolResult(success=False, output="", error="bad input")
    outcome = ExecutionOutcome.from_execution(
        ExecutionState(
            status=ExecutionStatus.FAILED,
            current_step_id="calculate",
            error="bad input",
        ),
        (failed,),
    )

    feedback = outcome.to_feedback()

    assert feedback.success is False
    assert feedback.status == ExecutionStatus.FAILED
    assert feedback.completed_steps == ()
    assert feedback.current_step_id == "calculate"
    assert feedback.error == "bad input"
    assert feedback.step_results[0].step_id == "calculate"
    assert feedback.step_results[0].success is False
    assert feedback.step_results[0].error == "bad input"
    assert feedback.final_output is None


def test_feedback_preserves_cancellation_status():
    outcome = ExecutionOutcome.from_execution(
        ExecutionState(
            status=ExecutionStatus.CANCELLED,
            current_step_id="second",
            completed_steps=("first",),
        ),
        (),
    )

    feedback = outcome.to_feedback()

    assert feedback.success is False
    assert feedback.status == ExecutionStatus.CANCELLED
    assert feedback.current_step_id == "second"
    assert feedback.error is None


def test_feedback_handles_empty_results():
    feedback = ExecutionOutcome.from_execution(
        ExecutionState(),
        (),
    ).to_feedback()

    assert feedback.step_results == ()
    assert feedback.final_output is None


def test_feedback_is_immutable():
    feedback = ExecutionOutcome.from_execution(
        ExecutionState(status=ExecutionStatus.COMPLETED),
        (),
    ).to_feedback()

    try:
        feedback.status = ExecutionStatus.FAILED
    except FrozenInstanceError:
        pass
    else:
        raise AssertionError("Expected FrozenInstanceError")
