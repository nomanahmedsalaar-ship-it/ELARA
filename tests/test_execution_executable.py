from elara.execution.bridge import ExecutionBridge
from elara.execution.context import ExecutionContext
from elara.execution.executable import ExecutableOrchestrator
from elara.execution.goal import ExecutionGoal
from elara.execution.plan import ExecutionPlan, ExecutionStep
from elara.execution.state import ExecutionStatus
from elara.tools.base import ToolResult


class RecordingBridge(ExecutionBridge):
    def __init__(self):
        self.steps = []

    def execute(self, step):
        self.steps.append(step.id)
        return ToolResult(
            success=True,
            output=f"result-{step.id}",
        )


def make_plan():
    return ExecutionPlan(
        goal=ExecutionGoal(
            description="Execute dependent steps",
            success_criteria=("All steps complete",),
        ),
        steps=(
            ExecutionStep(
                id="first",
                description="First step",
            ),
            ExecutionStep(
                id="second",
                description="Second step",
                depends_on=("first",),
            ),
            ExecutionStep(
                id="third",
                description="Third step",
                depends_on=("second",),
            ),
        ),
    )


def test_executable_orchestrator_runs_dependent_steps_in_order():
    orchestrator = ExecutableOrchestrator(make_plan())
    bridge = RecordingBridge()

    orchestrator.start()

    assert orchestrator.state.current_step_id == "first"

    result = orchestrator.execute_current_step(bridge)
    assert result.success is True
    assert orchestrator.state.current_step_id == "second"

    result = orchestrator.execute_current_step(bridge)
    assert result.success is True
    assert orchestrator.state.current_step_id == "third"

    result = orchestrator.execute_current_step(bridge)
    assert result.success is True

    assert bridge.steps == ["first", "second", "third"]
    assert orchestrator.state.status == ExecutionStatus.COMPLETED
    assert orchestrator.state.completed_steps == (
        "first",
        "second",
        "third",
    )


def test_executable_orchestrator_records_results_in_context():
    context = ExecutionContext()
    orchestrator = ExecutableOrchestrator(
        make_plan(),
        context=context,
    )
    bridge = RecordingBridge()

    orchestrator.start()

    first = orchestrator.execute_current_step(bridge)
    second = orchestrator.execute_current_step(bridge)

    assert context.require("first") == first
    assert context.require("second") == second
    assert context.get("third") is None


def test_executable_orchestrator_stops_after_failed_step():
    orchestrator = ExecutableOrchestrator(make_plan())

    class FailingBridge(ExecutionBridge):
        def __init__(self):
            self.steps = []

        def execute(self, step):
            self.steps.append(step.id)

            if step.id == "second":
                return ToolResult(
                    success=False,
                    output="",
                    error="second failed",
                )

            return ToolResult(
                success=True,
                output=f"result-{step.id}",
            )

    bridge = FailingBridge()

    orchestrator.start()

    first = orchestrator.execute_current_step(bridge)
    assert first.success is True

    second = orchestrator.execute_current_step(bridge)
    assert second.success is False

    assert bridge.steps == ["first", "second"]
    assert orchestrator.state.status == ExecutionStatus.FAILED
    assert orchestrator.state.current_step_id == "second"
    assert orchestrator.state.completed_steps == ("first",)
    assert orchestrator.state.error == "second failed"


def test_executable_orchestrator_records_failed_result_in_context():
    context = ExecutionContext()
    orchestrator = ExecutableOrchestrator(
        make_plan(),
        context=context,
    )

    class FailingBridge(ExecutionBridge):
        def __init__(self):
            self.steps = []

        def execute(self, step):
            if step.id == "first":
                return ToolResult(
                    success=False,
                    output="",
                    error="first failed",
                )

            return ToolResult(
                success=True,
                output=f"result-{step.id}",
            )

    bridge = FailingBridge()

    orchestrator.start()

    result = orchestrator.execute_current_step(bridge)

    assert result.success is False
    assert context.require("first") == result


def test_executable_orchestrator_resolves_result_reference_before_dispatch():
    plan = ExecutionPlan(
        goal=ExecutionGoal(description="Resolve result"),
        steps=(
            ExecutionStep(
                id="first",
                description="First step",
                tool_name="first-tool",
            ),
            ExecutionStep(
                id="second",
                description="Second step",
                tool_name="second-tool",
                arguments=(("value", {"$result": "first"}),),
                depends_on=("first",),
            ),
        ),
    )
    context = ExecutionContext()
    orchestrator = ExecutableOrchestrator(plan, context=context)
    dispatched_arguments = []

    class ArgumentRecordingBridge(ExecutionBridge):
        def __init__(self):
            self.steps = []

        def execute(self, step):
            self.steps.append(step.id)
            dispatched_arguments.append(dict(step.arguments))
            return ToolResult(success=True, output="first-output" if step.id == "first" else "done")

    orchestrator.start()
    orchestrator.execute_current_step(ArgumentRecordingBridge())
    orchestrator.execute_current_step(ArgumentRecordingBridge())

    assert dispatched_arguments == [
        {},
        {"value": "first-output"},
    ]


def test_executable_orchestrator_does_not_execute_cancelled_plan():
    orchestrator = ExecutableOrchestrator(make_plan())
    bridge = RecordingBridge()

    orchestrator.start()
    orchestrator.cancel()

    try:
        orchestrator.execute_current_step(bridge)
    except RuntimeError as exc:
        assert str(exc) == "Execution is not running"
    else:
        raise AssertionError("Expected RuntimeError")

    assert bridge.steps == []
