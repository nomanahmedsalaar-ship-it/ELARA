from elara.core import ElaraCore
from elara.execution import (
    ExecutionGoal,
    ExecutionPlan,
    ExecutionStep,
    StaticExecutionPlanner,
)


def test_core_executes_goal_through_planner(tmp_path):
    goal = ExecutionGoal(
        description="Calculate 6 * 7",
    )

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

    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
        execution_planner=StaticExecutionPlanner(plan),
    )

    result = core.execute_goal(goal)

    assert result.state.status.value == "completed"
    assert result.state.completed_steps == ("calculate",)
    assert result.results[0].success is True
    assert result.results[0].output == "42"


def test_core_rejects_goal_without_planner(tmp_path):
    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
    )

    goal = ExecutionGoal(
        description="Calculate 6 * 7",
    )

    try:
        core.execute_goal(goal)
    except RuntimeError as exc:
        assert str(exc) == "No execution planner configured"
    else:
        raise AssertionError("Expected RuntimeError")
