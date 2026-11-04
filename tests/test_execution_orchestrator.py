from elara.execution.goal import ExecutionGoal
from elara.execution.orchestrator import ExecutionOrchestrator
from elara.execution.plan import ExecutionPlan, ExecutionStep
from elara.execution.state import ExecutionStatus


def make_plan():
    goal = ExecutionGoal(
        description="Complete test task",
        success_criteria=("All steps complete",),
    )

    return ExecutionPlan(
        goal=goal,
        steps=(
            ExecutionStep(
                id="step_1",
                description="First step",
            ),
            ExecutionStep(
                id="step_2",
                description="Second step",
                depends_on=("step_1",),
            ),
            ExecutionStep(
                id="step_3",
                description="Third step",
                depends_on=("step_2",),
            ),
        ),
    )


def test_orchestrator_starts_with_first_available_step():
    orchestrator = ExecutionOrchestrator(make_plan())

    state = orchestrator.start()

    assert state.status == ExecutionStatus.RUNNING
    assert state.current_step_id == "step_1"
    assert state.completed_steps == ()


def test_orchestrator_advances_after_step_completion():
    orchestrator = ExecutionOrchestrator(make_plan())

    orchestrator.start()
    state = orchestrator.complete_current_step()

    assert state.status == ExecutionStatus.RUNNING
    assert state.current_step_id == "step_2"
    assert state.completed_steps == ("step_1",)


def test_orchestrator_completes_after_final_step():
    orchestrator = ExecutionOrchestrator(make_plan())

    orchestrator.start()
    orchestrator.complete_current_step()
    orchestrator.complete_current_step()
    state = orchestrator.complete_current_step()

    assert state.status == ExecutionStatus.COMPLETED
    assert state.current_step_id is None
    assert state.completed_steps == (
        "step_1",
        "step_2",
        "step_3",
    )


def test_orchestrator_can_fail():
    orchestrator = ExecutionOrchestrator(make_plan())

    orchestrator.start()
    state = orchestrator.fail("Tool execution failed")

    assert state.status == ExecutionStatus.FAILED
    assert state.error == "Tool execution failed"
    assert state.current_step_id == "step_1"


def test_orchestrator_can_cancel():
    orchestrator = ExecutionOrchestrator(make_plan())

    orchestrator.start()
    state = orchestrator.cancel()

    assert state.status == ExecutionStatus.CANCELLED
    assert state.current_step_id == "step_1"


def test_orchestrator_respects_dependencies():
    goal = ExecutionGoal(description="Dependency test")

    plan = ExecutionPlan(
        goal=goal,
        steps=(
            ExecutionStep(
                id="first",
                description="First",
            ),
            ExecutionStep(
                id="second",
                description="Second",
                depends_on=("first",),
            ),
        ),
    )

    orchestrator = ExecutionOrchestrator(plan)

    state = orchestrator.start()

    assert state.current_step_id == "first"

    state = orchestrator.complete_current_step()

    assert state.current_step_id == "second"


def test_orchestrator_rejects_second_start():
    orchestrator = ExecutionOrchestrator(make_plan())

    orchestrator.start()

    try:
        orchestrator.start()
    except RuntimeError as exc:
        assert "already started" in str(exc)
    else:
        raise AssertionError("Expected RuntimeError")


def test_orchestrator_rejects_empty_failure():
    orchestrator = ExecutionOrchestrator(make_plan())

    orchestrator.start()

    try:
        orchestrator.fail("   ")
    except ValueError as exc:
        assert "requires an error" in str(exc)
    else:
        raise AssertionError("Expected ValueError")
