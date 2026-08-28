from elara.execution.bridge import ExecutionBridge
from elara.execution.context import ExecutionContext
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
    assert result.context.require("calculate") == result.results[0]


def test_execution_result_exposes_consistent_outcome():
    service = make_service()
    plan = ExecutionPlan(
        goal=ExecutionGoal(description="Calculate"),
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
    outcome = result.outcome

    assert outcome.success is True
    assert outcome.status == result.state.status
    assert outcome.completed_steps == result.state.completed_steps
    assert outcome.current_step_id == result.state.current_step_id
    assert outcome.error == result.state.error
    assert outcome.step_results == result.results


def test_execution_service_creates_fresh_context_for_execution():
    service = make_service()

    result = service.execute(
        ExecutionPlan(
            goal=ExecutionGoal(description="Calculate"),
            steps=(
                ExecutionStep(
                    id="calculate",
                    description="Run calculator",
                    tool_name="calculator",
                    arguments=(("expression", "2 + 2"),),
                ),
            ),
        )
    )

    assert isinstance(result.context, ExecutionContext)
    assert result.context.require("calculate") == result.results[0]


def test_execution_service_uses_independent_contexts_for_each_execution():
    service = make_service()

    plan = ExecutionPlan(
        goal=ExecutionGoal(description="Calculate"),
        steps=(
            ExecutionStep(
                id="calculate",
                description="Run calculator",
                tool_name="calculator",
                arguments=(("expression", "2 + 2"),),
            ),
        ),
    )

    first = service.execute(plan)
    second = service.execute(plan)

    assert first.context is not second.context
    assert first.context.require("calculate") == first.results[0]
    assert second.context.require("calculate") == second.results[0]


def test_execution_service_uses_execute_time_context():
    context = ExecutionContext()
    service = make_service()

    result = service.execute(
        ExecutionPlan(
            goal=ExecutionGoal(description="Calculate"),
            steps=(
                ExecutionStep(
                    id="calculate",
                    description="Run calculator",
                    tool_name="calculator",
                    arguments=(("expression", "2 + 2"),),
                ),
            ),
        ),
        context=context,
    )

    assert result.context is context
    assert context.require("calculate") == result.results[0]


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
    assert result.context.require("broken") == result.results[0]


def test_execution_service_rejects_empty_plan():
    service = make_service()
    plan = ExecutionPlan(
        goal=ExecutionGoal(description="Empty plan"),
        steps=(),
    )

    try:
        service.execute(plan)
    except ValueError as exc:
        assert str(exc) == "Execution plan must contain at least one step"
    else:
        raise AssertionError("Expected ValueError")


def test_execution_service_rejects_toolless_step():
    service = make_service()
    plan = ExecutionPlan(
        goal=ExecutionGoal(description="Tool-less step"),
        steps=(ExecutionStep(id="step", description="No tool"),),
    )

    try:
        service.execute(plan)
    except ValueError as exc:
        assert str(exc) == "Execution step has no tool: step"
    else:
        raise AssertionError("Expected ValueError")


def test_execution_service_rejects_unknown_dependency():
    service = make_service()
    plan = object.__new__(ExecutionPlan)
    object.__setattr__(plan, "goal", ExecutionGoal(description="Unknown dependency"))
    object.__setattr__(
        plan,
        "steps",
        (
            ExecutionStep(
                id="step",
                description="Unknown dependency",
                tool_name="calculator",
                depends_on=("missing",),
            ),
        ),
    )

    try:
        service.execute(plan)
    except ValueError as exc:
        assert str(exc) == "Step depends on unknown step ids: missing"
    else:
        raise AssertionError("Expected ValueError")


def test_execution_service_rejects_dependency_cycle():
    service = make_service()
    plan = ExecutionPlan(
        goal=ExecutionGoal(description="Dependency cycle"),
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

    try:
        service.execute(plan)
    except ValueError as exc:
        assert str(exc) == "Execution plan contains a dependency cycle"
    else:
        raise AssertionError("Expected ValueError")
