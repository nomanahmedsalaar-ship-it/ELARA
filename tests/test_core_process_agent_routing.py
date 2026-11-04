from elara.brain import BrainProvider, BrainResponse
from elara.core import ElaraCore
from elara.execution import (
    ExecutionGoal,
    ExecutionPlan,
    ExecutionStep,
    StaticExecutionPlanner,
)


class RecordingBrain(BrainProvider):
    def __init__(self):
        self.requests = []

    def generate(self, request):
        self.requests.append(request)

        return BrainResponse(
            content='{"action":"response","message":"ok"}',
            provider="test",
        )


def make_calculation_plan(goal: ExecutionGoal) -> ExecutionPlan:
    return ExecutionPlan(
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


def test_core_process_routes_execution_to_calculator_agent(tmp_path):
    brain = RecordingBrain()
    goal = ExecutionGoal("Calculate 6 * 7")

    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
        brain=brain,
        execution_planner=StaticExecutionPlanner(
            make_calculation_plan(goal)
        ),
    )

    response = core.process(
        "Calculate 6 * 7",
        task_type="execution",
    )

    assert response.provider == "execution"
    assert response.content == "42"

    runtime = core.agent_runtimes["calculator"]

    assert runtime.status.value == "completed"
    assert core.agent_orchestrator.runtimes["calculator"] is runtime
    assert core.agent_health_monitor.healthy is True


def test_core_process_does_not_send_execution_goal_to_brain(tmp_path):
    brain = RecordingBrain()
    goal = ExecutionGoal("Calculate 6 * 7")

    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
        brain=brain,
        execution_planner=StaticExecutionPlanner(
            make_calculation_plan(goal)
        ),
    )

    response = core.process(
        "Calculate 6 * 7",
        task_type="execution",
    )

    assert response.provider == "execution"
    assert response.content == "42"

    assert brain.requests == []


def test_core_process_rejects_unsupported_agent_goal(tmp_path):
    brain = RecordingBrain()
    goal = ExecutionGoal("Calculate 6 * 7")

    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
        brain=brain,
        execution_planner=StaticExecutionPlanner(
            make_calculation_plan(goal)
        ),
    )

    try:
        core.process(
            "Write a document",
            task_type="execution",
        )
    except RuntimeError as exc:
        assert "No agent can handle goal" in str(exc)
    else:
        raise AssertionError(
            "Unsupported execution goal should be rejected"
        )

    assert brain.requests == []

def make_computer_plan(goal: ExecutionGoal) -> ExecutionPlan:
    import sys
    cmd = "Get-Location" if sys.platform == "win32" else "pwd"
    return ExecutionPlan(
        goal=goal,
        steps=(
            ExecutionStep(
                id="location",
                description="Inspect current working directory",
                tool_name="terminal",
                arguments=(("command", cmd),),
            ),
        ),
    )


def test_core_process_routes_execution_to_computer_agent(tmp_path):
    brain = RecordingBrain()
    goal = ExecutionGoal(
        "Inspect the current working directory using terminal",
        capabilities=("terminal",),
    )

    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
        brain=brain,
        execution_planner=StaticExecutionPlanner(
            make_computer_plan(goal)
        ),
    )

    response = core.process(
        "Inspect the current working directory using terminal",
        task_type="execution",
        capabilities=("terminal",),
    )

    assert response.provider == "execution"
    assert "ELARA" in response.content.upper()

    runtime = core.agent_runtimes["computer"]

    assert runtime.status.value == "completed"
    assert core.agent_orchestrator.runtimes["computer"] is runtime
    assert core.agent_health_monitor.healthy is True

    assert brain.requests == []
from elara.brain import BrainProvider, BrainResponse
from elara.core import ElaraCore
from elara.execution import ExecutionGoal, ExecutionPlan, ExecutionStep, StaticExecutionPlanner


class RecordingBrain(BrainProvider):
    def __init__(self):
        self.requests = []

    def generate(self, request):
        self.requests.append(request)
        return BrainResponse(
            content='{"action":"response","message":"ok"}',
            provider="test",
        )


def test_core_process_routes_explicit_terminal_capability_to_computer(tmp_path):
    brain = RecordingBrain()

    goal = ExecutionGoal(
        "Inspect the current working directory",
        capabilities=("terminal",),
    )

    import sys
    cmd = "Get-Location" if sys.platform == "win32" else "pwd"
    plan = ExecutionPlan(
        goal=goal,
        steps=(
            ExecutionStep(
                id="location",
                description="Inspect current working directory",
                tool_name="terminal",
                arguments=(("command", cmd),),
            ),
        ),
    )

    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
        brain=brain,
        execution_planner=StaticExecutionPlanner(plan),
    )

    response = core.process(
        "Inspect the current working directory",
        task_type="execution",
        capabilities=("terminal",),
    )

    assert response.provider == "execution"
    assert "ELARA" in response.content.upper()

    runtime = core.agent_runtimes["computer"]

    assert runtime.status.value == "completed"
    assert core.agent_orchestrator.runtimes["computer"] is runtime
    assert core.agent_health_monitor.healthy is True
    assert brain.requests == []



def test_core_process_replans_after_execution_verification_failure(tmp_path):
    brain = RecordingBrain()

    goal = ExecutionGoal(
        "Calculate the requested value",
        success_criteria=("output contains 100",),
    )

    wrong_plan = ExecutionPlan(
        goal=goal,
        steps=(
            ExecutionStep(
                id="wrong",
                description="Calculate wrong value",
                tool_name="calculator",
                arguments=(("expression", "2 + 2"),),
            ),
        ),
    )

    correct_plan = ExecutionPlan(
        goal=goal,
        steps=(
            ExecutionStep(
                id="correct",
                description="Calculate correct value",
                tool_name="calculator",
                arguments=(("expression", "100"),),
            ),
        ),
    )

    class ReplanningPlanner(StaticExecutionPlanner):
        def __init__(self):
            self.calls = 0

        def plan(
            self,
            goal,
            execution_feedback=None,
            agent_context=None,
        ):
            self.calls += 1

            if self.calls == 1:
                return wrong_plan

            return correct_plan

    planner = ReplanningPlanner()

    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
        brain=brain,
        execution_planner=planner,
        max_replan_attempts=1,
    )

    response = core.process(
        "Calculate the requested value",
        task_type="execution",
    )

    assert response.provider == "execution"
    assert response.content == "100"

    assert planner.calls == 2
    assert brain.requests == []

    runtime = core.agent_runtimes["calculator"]
    assert runtime.status.value == "completed"
    assert core.agent_health_monitor.healthy is True

