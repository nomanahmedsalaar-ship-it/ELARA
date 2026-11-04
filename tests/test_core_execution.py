from elara.core import ElaraCore
from elara.execution import ExecutionGoal, ExecutionPlan, ExecutionStep


def test_core_executes_plan(tmp_path):
    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
    )

    plan = ExecutionPlan(
        goal=ExecutionGoal(
            description="Calculate 6 * 7",
        ),
        steps=(
            ExecutionStep(
                id="calculate",
                description="Run calculator",
                tool_name="calculator",
                arguments=(("expression", "6 * 7"),),
            ),
        ),
    )

    result = core.execute_plan(plan)

    assert result.state.status.value == "completed"
    assert result.state.completed_steps == ("calculate",)
    assert result.results[0].success is True
    assert result.results[0].output == "42"


def test_core_execution_service_is_available(tmp_path):
    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
    )

    assert core.execution_service is not None
