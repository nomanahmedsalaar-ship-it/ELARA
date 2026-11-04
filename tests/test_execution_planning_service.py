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

def test_planning_service_retries_when_first_plan_is_invalid():
    goal = ExecutionGoal(description="Calculate 6 * 7")

    invalid_plan = ExecutionPlan(
        goal=goal,
        steps=(
            ExecutionStep(
                id="report",
                description="Report the result",
                tool_name=None,
            ),
        ),
    )

    valid_plan = ExecutionPlan(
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

    class RetryingPlanner:
        def __init__(self):
            self.calls = []

        def plan(self, goal, execution_feedback=None, agent_context=None):
            self.calls.append(execution_feedback)
            if len(self.calls) == 1:
                return invalid_plan
            return valid_plan

    planner = RetryingPlanner()
    registry = ToolRegistry()
    registry.register(CalculatorTool())
    executor = ToolExecutor(registry)
    bridge = ExecutionBridge(executor)

    service = ExecutionPlanningService(
        planner=planner,
        validator=ExecutionPlanValidator(),
        execution_service=ExecutionService(bridge),
        max_validation_retries=1,
    )

    assert service.plan(goal) == valid_plan
    assert len(planner.calls) == 2
    assert planner.calls[0] is None
    assert planner.calls[1] is not None
    assert planner.calls[1].success is False
    assert planner.calls[1].status.value == "failed"
    assert "no tool" in planner.calls[1].error.lower()


def test_planning_service_stops_after_validation_retry_limit():
    goal = ExecutionGoal(description="Calculate 6 * 7")

    invalid_plan = ExecutionPlan(
        goal=goal,
        steps=(
            ExecutionStep(
                id="report",
                description="Report the result",
                tool_name=None,
            ),
        ),
    )

    class AlwaysInvalidPlanner:
        def __init__(self):
            self.calls = 0

        def plan(self, goal, execution_feedback=None, agent_context=None):
            self.calls += 1
            return invalid_plan

    planner = AlwaysInvalidPlanner()

    registry = ToolRegistry()
    registry.register(CalculatorTool())
    executor = ToolExecutor(registry)
    bridge = ExecutionBridge(executor)

    service = ExecutionPlanningService(
        planner=planner,
        validator=ExecutionPlanValidator(),
        execution_service=ExecutionService(bridge),
        max_validation_retries=1,
    )

    try:
        service.plan(goal)
    except ValueError as exc:
        assert "no tool" in str(exc).lower()
    else:
        raise AssertionError("Expected validation failure")

    assert planner.calls == 2

def test_planning_service_forwards_agent_context():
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

    class ContextCapturingPlanner:
        def __init__(self):
            self.received_context = None

        def plan(self, goal, execution_feedback=None, agent_context=None):
            self.received_context = agent_context
            return plan

    planner = ContextCapturingPlanner()

    registry = ToolRegistry()
    registry.register(CalculatorTool())
    executor = ToolExecutor(registry)
    bridge = ExecutionBridge(executor)

    service = ExecutionPlanningService(
        planner=planner,
        validator=ExecutionPlanValidator(),
        execution_service=ExecutionService(bridge),
    )

    from elara.agents.context import AgentExecutionContext

    agent_context = AgentExecutionContext(
        agent_name="calculator",
        agent_role="Calculation specialist",
        capabilities=("calculate",),
    )

    assert service.plan(
        goal,
        agent_context=agent_context,
    ) == plan

    assert planner.received_context is agent_context
