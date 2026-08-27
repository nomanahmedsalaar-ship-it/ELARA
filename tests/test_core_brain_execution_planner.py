from elara.brain import BrainProvider, BrainResponse
from elara.core import ElaraCore
from elara.execution import ExecutionGoal


class PlanningBrain(BrainProvider):
    def __init__(self):
        self.requests = []

    def generate(self, request):
        self.requests.append(request)

        return BrainResponse(
            content=(
                '{"steps":['
                '{"id":"calculate",'
                '"description":"Run calculator",'
                '"tool":"calculator",'
                '"arguments":{"expression":"6 * 7"},'
                '"depends_on":[]}'
                ']}'
            ),
            provider="test",
        )


def test_core_auto_configures_brain_execution_planner(tmp_path):
    brain = PlanningBrain()

    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
        brain=brain,
    )

    goal = ExecutionGoal(
        description="Calculate 6 * 7",
    )

    result = core.execute_goal(goal)

    assert result.state.status.value == "completed"
    assert result.state.completed_steps == ("calculate",)
    assert result.results[0].success is True
    assert result.results[0].output == "42"

    assert len(brain.requests) == 1
    assert "execution planning brain" in brain.requests[0].tool_protocol
    assert "calculator" in brain.requests[0].tool_context


def test_core_explicit_planner_overrides_brain_planner(tmp_path):
    from elara.execution import (
        ExecutionPlan,
        ExecutionStep,
        StaticExecutionPlanner,
    )

    brain = PlanningBrain()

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

    explicit_planner = StaticExecutionPlanner(plan)

    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
        brain=brain,
        execution_planner=explicit_planner,
    )

    assert core.execution_planner is explicit_planner

    result = core.execute_goal(goal)

    assert result.state.status.value == "completed"
    assert result.results[0].output == "42"

    assert brain.requests == []
