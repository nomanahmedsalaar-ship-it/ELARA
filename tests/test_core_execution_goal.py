from elara.brain import BrainResponse
from elara.core import ElaraCore
from elara.execution import (
    ExecutionGoal,
    ExecutionPlan,
    ExecutionStep,
    StaticExecutionPlanner,
)


class FakePlanningBrain:
    def generate(self, request):
        return BrainResponse(
            content=(
                '{"steps":['
                '{"id":"calculate",'
                '"description":"Calculate result",'
                '"tool":"calculator",'
                '"arguments":{"expression":"6 * 7"},'
                '"depends_on":[]}'
                ']}'
            ),
            provider="fake",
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


def test_core_executes_goal_with_default_planner(tmp_path):
    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
        brain=FakePlanningBrain(),
    )

    goal = ExecutionGoal(
        description="Calculate 6 * 7",
    )

    result = core.execute_goal(goal)

    assert result.state.status.value == "completed"
    assert result.results[0].success is True
    assert result.results[0].output == "42"
