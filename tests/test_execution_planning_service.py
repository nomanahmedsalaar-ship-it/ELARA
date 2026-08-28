from elara.execution import (
    ExecutionGoal,
    ExecutionPlan,
    ExecutionPlanValidator,
    ExecutionPlanningService,
    ExecutionService,
    ExecutionStep,
    StaticExecutionPlanner,
)
from elara.execution.bridge import ExecutionBridge
from elara.execution.context import ExecutionContext
from elara.tools import CalculatorTool, ToolExecutor, ToolRegistry


def make_service(plan):
    registry = ToolRegistry()
    registry.register(CalculatorTool())

    executor = ToolExecutor(registry)
    bridge = ExecutionBridge(executor)

    return ExecutionPlanningService(
        planner=StaticExecutionPlanner(plan),
        validator=ExecutionPlanValidator(),
        execution_service=ExecutionService(bridge),
    )


def test_planning_service_creates_valid_plan():
    goal = ExecutionGoal(description="Calculate 6 * 7")

    plan = ExecutionPlan(
        goal=goal,
        steps=(
            ExecutionStep(
                id="calculate",
                description="Run calculator",
                tool_name="calculator",
                arguments=(("expression", "6 * 7"),),
            ),
        ),
    )

    service = make_service(plan)

    assert service.plan(goal) == plan


def test_planning_service_executes_goal():
    goal = ExecutionGoal(description="Calculate 6 * 7")

    plan = ExecutionPlan(
        goal=goal,
        steps=(
            ExecutionStep(
                id="calculate",
                description="Run calculator",
                tool_name="calculator",
                arguments=(("expression", "6 * 7"),),
            ),
        ),
    )

    service = make_service(plan)

    result = service.execute(goal)

    assert result.state.status.value == "completed"
    assert result.state.completed_steps == ("calculate",)
    assert result.results[0].success is True
    assert result.results[0].output == "42"
    assert result.context.require("calculate") == result.results[0]


def test_planning_service_forwards_execute_time_context():
    goal = ExecutionGoal(description="Calculate 6 * 7")
    plan = ExecutionPlan(
        goal=goal,
        steps=(
            ExecutionStep(
                id="calculate",
                description="Run calculator",
                tool_name="calculator",
                arguments=(("expression", "6 * 7"),),
            ),
        ),
    )
    context = ExecutionContext()

    result = make_service(plan).execute(goal, context=context)

    assert result.context is context
    assert context.require("calculate") == result.results[0]
