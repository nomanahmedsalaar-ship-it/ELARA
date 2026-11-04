from dataclasses import FrozenInstanceError

from elara.execution import (
    ExecutionFeedback,
    ExecutionOutcome,
    ExecutionStepFeedback,
    ExecutionState,
    ExecutionStatus,
)
from elara.execution.feedback import MAX_FORMATTED_VALUE_LENGTH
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
    assert feedback.format() == (
        "Success: True\n"
        "Status: completed\n"
        "Completed steps: first, second\n"
        "Current step: none\n"
        "Error: none\n"
        "Step results:\n"
        "- first: success=True; output=4; error=none\n"
        "- second: success=True; output=15; error=none"
    )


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
    assert "Success: False" in feedback.format()
    assert "Status: failed" in feedback.format()
    assert "Current step: calculate" in feedback.format()
    assert "Error: bad input" in feedback.format()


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


def test_feedback_formats_normal_output_and_error():
    feedback = ExecutionFeedback(
        success=False,
        status=ExecutionStatus.FAILED,
        error="execution failed",
        step_results=(
            ExecutionStepFeedback(
                step_id="calculate",
                success=False,
                output="partial result",
                error="invalid expression",
            ),
        ),
    )

    formatted = feedback.format()

    assert "Error: execution failed" in formatted
    assert "output=partial result" in formatted
    assert "error=invalid expression" in formatted


def test_feedback_truncates_long_output_and_error():
    long_output = "o" * (MAX_FORMATTED_VALUE_LENGTH + 20)
    long_error = "e" * (MAX_FORMATTED_VALUE_LENGTH + 20)
    feedback = ExecutionFeedback(
        success=False,
        status=ExecutionStatus.FAILED,
        error=long_error,
        step_results=(
            ExecutionStepFeedback(
                step_id="calculate",
                success=False,
                output=long_output,
                error=long_error,
            ),
        ),
    )

    formatted = feedback.format()

    assert long_output not in formatted
    assert long_error not in formatted
    assert formatted.count("[truncated]") == 3
    assert len(formatted.split("output=", 1)[1].split(";", 1)[0]) <= (
        MAX_FORMATTED_VALUE_LENGTH
    )


def test_feedback_formatting_is_deterministic():
    feedback = ExecutionFeedback(
        success=True,
        status=ExecutionStatus.COMPLETED,
        completed_steps=("calculate",),
        step_results=(
            ExecutionStepFeedback(
                step_id="calculate",
                success=True,
                output="42",
            ),
        ),
    )

    assert feedback.format() == feedback.format()

def test_feedback_maps_completed_and_failed_step_ids_in_order():
    first = ToolResult(success=True, output="42")
    second = ToolResult(success=False, output="", error="bad input")

    outcome = ExecutionOutcome.from_execution(
        ExecutionState(
            status=ExecutionStatus.FAILED,
            current_step_id="second",
            completed_steps=("first",),
            error="bad input",
        ),
        (first, second),
    )

    feedback = outcome.to_feedback()

    assert [item.step_id for item in feedback.step_results] == [
        "first",
        "second",
    ]
    assert feedback.step_results[0].success is True
    assert feedback.step_results[0].output == "42"
    assert feedback.step_results[1].success is False
    assert feedback.step_results[1].error == "bad input"

