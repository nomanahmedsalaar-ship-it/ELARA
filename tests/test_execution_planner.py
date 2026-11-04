from elara.execution import ExecutionGoal, ExecutionPlan, ExecutionStep
from elara.execution.planner import ExecutionPlanner
from elara.execution.static_planner import StaticExecutionPlanner


def test_planner_interface_requires_implementation():
    planner = ExecutionPlanner()

    goal = ExecutionGoal(description="Calculate 2 + 2")

    try:
        planner.plan(goal)
    except NotImplementedError:
        pass
    else:
        raise AssertionError("ExecutionPlanner must require implementation")


def test_static_planner_returns_matching_plan():
    goal = ExecutionGoal(description="Calculate 2 + 2")

    plan = ExecutionPlan(
        goal=goal,
        steps=(
            ExecutionStep(
                id="calculate",
                description="Run calculator",
                tool_name="calculator",
                arguments=(("expression", "2 + 2"),),
            ),
        ),
    )

    planner = StaticExecutionPlanner(plan)

    assert planner.plan(goal) == plan


def test_static_planner_rejects_different_goal():
    goal = ExecutionGoal(description="Calculate 2 + 2")

    plan = ExecutionPlan(
        goal=goal,
        steps=(
            ExecutionStep(
                id="calculate",
                description="Run calculator",
                tool_name="calculator",
                arguments=(("expression", "2 + 2"),),
            ),
        ),
    )

    planner = StaticExecutionPlanner(plan)

    other_goal = ExecutionGoal(description="Calculate 3 + 3")

    try:
        planner.plan(other_goal)
    except ValueError as exc:
        assert str(exc) == "Execution plan goal does not match requested goal"
    else:
        raise AssertionError("Planner must reject mismatched goals")
from elara.execution import ExecutionFeedback, ExecutionStatus


def test_planner_interface_accepts_execution_feedback():
    planner = ExecutionPlanner()

    goal = ExecutionGoal(description="Recover calculation")
    feedback = ExecutionFeedback(
        success=False,
        status=ExecutionStatus.FAILED,
        current_step_id="calculate",
        error="bad input",
    )

    try:
        planner.plan(goal, execution_feedback=feedback)
    except NotImplementedError:
        pass
    else:
        raise AssertionError("ExecutionPlanner must require implementation")
def test_static_planner_ignores_execution_feedback():
    goal = ExecutionGoal(description="Calculate 2 + 2")

    plan = ExecutionPlan(
        goal=goal,
        steps=(
            ExecutionStep(
                id="calculate",
                description="Run calculator",
                tool_name="calculator",
                arguments=(("expression", "2 + 2"),),
            ),
        ),
    )

    feedback = ExecutionFeedback(
        success=False,
        status=ExecutionStatus.FAILED,
        current_step_id="calculate",
        error="bad input",
    )

    planner = StaticExecutionPlanner(plan)

    assert planner.plan(
        goal,
        execution_feedback=feedback,
    ) == plan

