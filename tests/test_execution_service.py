from elara.execution.bridge import ExecutionBridge
from elara.execution.plan import ExecutionGoal, ExecutionPlan, ExecutionStep
from elara.execution.service import ExecutionService
from elara.tools import CalculatorTool, ToolRegistry, ToolExecutor


def make_service() -> ExecutionService:
    registry = ToolRegistry()
    registry.register(CalculatorTool())

    executor = ToolExecutor(registry)
    bridge = ExecutionBridge(executor)

    return ExecutionService(bridge)


def test_execution_service_executes_plan():
    service = make_service()

    plan = ExecutionPlan(
        goal=ExecutionGoal(
            description="Calculate 2 + 2",
        ),
        steps=(
            ExecutionStep(
                id="calculate",
                description="Run calculator",
                tool_name="calculator",
                arguments=(("expression", "2 + 2"),),
            ),
        ),
    )

    result = service.execute(plan)

    assert result.state.status.value == "completed"
    assert result.state.completed_steps == ("calculate",)
    assert len(result.results) == 1
    assert result.results[0].success is True
    assert result.results[0].output == "4"


def test_execution_service_executes_multiple_steps():
    service = make_service()

    plan = ExecutionPlan(
        goal=ExecutionGoal(
            description="Perform two calculations",
        ),
        steps=(
            ExecutionStep(
                id="first",
                description="First calculation",
                tool_name="calculator",
                arguments=(("expression", "2 + 2"),),
            ),
            ExecutionStep(
                id="second",
                description="Second calculation",
                tool_name="calculator",
                arguments=(("expression", "10 + 5"),),
                depends_on=("first",),
            ),
        ),
    )

    result = service.execute(plan)

    assert result.state.status.value == "completed"
    assert result.state.completed_steps == ("first", "second")
    assert len(result.results) == 2
    assert result.results[0].output == "4"
    assert result.results[1].output == "15"


def test_execution_service_stops_on_failure():
    service = make_service()

    plan = ExecutionPlan(
        goal=ExecutionGoal(
            description="Fail execution",
        ),
        steps=(
            ExecutionStep(
                id="broken",
                description="Invalid calculator call",
                tool_name="calculator",
                arguments=(("expression", 123),),
            ),
        ),
    )

    result = service.execute(plan)

    assert result.state.status.value == "failed"
    assert result.state.current_step_id == "broken"
    assert len(result.results) == 1
    assert result.results[0].success is False
