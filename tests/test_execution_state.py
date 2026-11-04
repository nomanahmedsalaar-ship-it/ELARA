from elara.execution.state import ExecutionState, ExecutionStatus


def test_execution_state_defaults_to_pending() -> None:
    state = ExecutionState()

    assert state.status == ExecutionStatus.PENDING
    assert state.current_step_id is None
    assert state.completed_steps == ()
    assert state.error is None


def test_execution_state_tracks_running_step() -> None:
    state = ExecutionState(
        status=ExecutionStatus.RUNNING,
        current_step_id="step-2",
        completed_steps=("step-1",),
    )

    assert state.status == ExecutionStatus.RUNNING
    assert state.current_step_id == "step-2"
    assert state.completed_steps == ("step-1",)


def test_execution_state_tracks_completed_execution() -> None:
    state = ExecutionState(
        status=ExecutionStatus.COMPLETED,
        completed_steps=("step-1", "step-2"),
    )

    assert state.status == ExecutionStatus.COMPLETED
    assert state.completed_steps == ("step-1", "step-2")


def test_execution_state_requires_error_when_failed() -> None:
    try:
        ExecutionState(status=ExecutionStatus.FAILED)
    except ValueError as exc:
        assert str(exc) == "Failed execution requires an error"
    else:
        raise AssertionError("Expected ValueError")


def test_execution_state_rejects_error_when_not_failed() -> None:
    try:
        ExecutionState(
            status=ExecutionStatus.RUNNING,
            error="unexpected error",
        )
    except ValueError as exc:
        assert "only valid for failed executions" in str(exc)
    else:
        raise AssertionError("Expected ValueError")
