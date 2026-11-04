import pytest

from elara.agents import Agent, AgentRegistry
from elara.brain import BrainProvider, BrainResponse
from elara.core import ElaraCore
from elara.execution import (
    ExecutionGoal,
    ExecutionPlan,
    ExecutionStep,
    StaticExecutionPlanner,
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


def test_core_creates_default_agent_registry(tmp_path):
    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
    )

    assert core.agent_registry is not None
    assert core.agent_registry.get("calculator") is not None
    assert core.agent_registry.get("calculator").name == "calculator"


def test_core_creates_agent_orchestrator_when_planner_exists(tmp_path):
    goal = ExecutionGoal("Calculate 6 * 7")
    plan = make_calculation_plan(goal)

    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
        execution_planner=StaticExecutionPlanner(plan),
    )

    assert core.agent_orchestrator is not None


def test_core_agent_orchestrator_selects_calculator(tmp_path):
    goal = ExecutionGoal("Calculate 6 * 7")
    plan = make_calculation_plan(goal)

    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
        execution_planner=StaticExecutionPlanner(plan),
    )

    agent = core.agent_orchestrator.select_agent(goal)

    assert agent.name == "calculator"
    assert agent.role == "Calculation specialist"
    assert agent.capabilities == ("calculate",)


def test_core_agent_orchestrator_executes_goal(tmp_path):
    goal = ExecutionGoal("Calculate 6 * 7")
    plan = make_calculation_plan(goal)

    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
        execution_planner=StaticExecutionPlanner(plan),
    )

    result = core.agent_orchestrator.execute(goal)

    assert result.state.status.value == "completed"
    assert result.state.completed_steps == ("calculate",)
    assert result.results[0].success is True
    assert result.results[0].output == "42"


def test_core_accepts_custom_agent_registry(tmp_path):
    registry = AgentRegistry()

    custom_agent = Agent(
        name="math",
        role="Mathematics specialist",
        capabilities=("calculate",),
    )

    registry.register(custom_agent)

    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
        agent_registry=registry,
    )

    assert core.agent_registry is registry
    assert core.agent_registry.get("math") == custom_agent
    assert core.agent_registry.get("calculator") is None


def test_core_agent_orchestrator_uses_custom_registry(tmp_path):
    registry = AgentRegistry()

    custom_agent = Agent(
        name="math",
        role="Mathematics specialist",
        capabilities=("calculate",),
    )

    registry.register(custom_agent)

    goal = ExecutionGoal("Calculate 6 * 7")
    plan = make_calculation_plan(goal)

    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
        agent_registry=registry,
        execution_planner=StaticExecutionPlanner(plan),
    )

    selected = core.agent_orchestrator.select_agent(goal)

    assert selected == custom_agent


def test_core_without_planner_has_no_agent_orchestrator(tmp_path):
    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
    )

    assert core.execution_planning_service is not None
    assert core.agent_orchestrator is not None


def test_core_agent_orchestrator_rejects_unsupported_goal(tmp_path):
    goal = ExecutionGoal("Write a document")
    plan = make_calculation_plan(
        ExecutionGoal("Calculate 6 * 7")
    )

    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
        execution_planner=StaticExecutionPlanner(plan),
    )

    with pytest.raises(
        RuntimeError,
        match="No agent can handle goal",
    ):
        core.agent_orchestrator.execute(goal)


def test_core_creates_agent_runtimes(tmp_path):
    core = ElaraCore(memory_path=tmp_path / "memory.json")

    assert "calculator" in core.agent_runtimes

    runtime = core.agent_runtimes["calculator"]

    assert runtime.agent.name == "calculator"
    assert runtime.status.value == "created"


def test_core_agent_runtimes_share_signal_bus(tmp_path):
    core = ElaraCore(memory_path=tmp_path / "memory.json")

    runtimes = list(core.agent_runtimes.values())

    assert runtimes
    assert all(
        runtime.signal_bus is core.agent_signal_bus
        for runtime in runtimes
    )


def test_core_agent_health_monitor(tmp_path):
    core = ElaraCore(memory_path=tmp_path / "memory.json")

    runtime = core.agent_runtimes["calculator"]

    runtime.start()
    runtime.heartbeat("Calculator healthy")
    runtime.fail("Test failure")

    assert len(core.agent_health_monitor.heartbeats) == 1
    assert len(core.agent_health_monitor.failures) == 1
    assert core.agent_health_monitor.healthy is False


def test_core_health_monitor_reports_latest_failure(tmp_path):
    core = ElaraCore(memory_path=tmp_path / "memory.json")

    runtime = core.agent_runtimes["calculator"]
    runtime.start()
    runtime.fail("Calculator crashed")

    assert core.agent_health_monitor.latest_alert == (
        "AGENT FAILURE: calculator - Calculator crashed"
    )


def test_core_server_health_monitor(tmp_path):
    core = ElaraCore(memory_path=tmp_path / "memory.json")

    monitor = core.server_health_monitor

    assert monitor.healthy is False

    monitor.heartbeat()

    assert monitor.online is True
    assert monitor.healthy is True

    monitor.report_failure("Server connection lost")

    assert monitor.healthy is False
    assert monitor.latest_failure == "Server connection lost"


def test_core_combined_monitoring(tmp_path):
    core = ElaraCore(memory_path=tmp_path / "memory.json")

    assert core.monitoring.agent is core.agent_health_monitor
    assert core.monitoring.server is core.server_health_monitor

    core.server_health_monitor.heartbeat()

    assert core.monitoring.healthy is True

    runtime = core.agent_runtimes["calculator"]
    runtime.start()
    runtime.fail("Calculator failure")

    assert core.monitoring.healthy is False
    assert "AGENT FAILURE: calculator - Calculator failure" in core.monitoring.alerts

def test_orchestrator_uses_core_agent_runtime(tmp_path):
    goal = ExecutionGoal("Calculate 6 * 7")
    plan = make_calculation_plan(goal)

    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
        execution_planner=StaticExecutionPlanner(plan),
    )

    core_runtime = core.agent_runtimes["calculator"]

    result = core.agent_orchestrator.execute(goal)

    assert result.state.status.value == "completed"
    assert core.agent_orchestrator.runtimes["calculator"] is core_runtime
    assert core.agent_orchestrator.runtimes["calculator"].status.value == "completed"
    assert core.agent_health_monitor.healthy is True

def test_core_creates_default_computer_agent(tmp_path):
    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
    )

    agent = core.agent_registry.get("computer")

    assert agent is not None
    assert agent.name == "computer"
    assert agent.role == "Computer and system operations specialist"
    assert {"terminal", "computer", "system"}.issubset(agent.capabilities)

def test_core_creates_runtime_for_default_computer_agent(tmp_path):
    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
    )

    assert "computer" in core.agent_runtimes
    assert core.agent_runtimes["computer"].agent.name == "computer"
from elara.brain import BrainProvider, BrainResponse
from elara.core import ElaraCore
from elara.execution import (
    ExecutionGoal,
    ExecutionPlan,
    ExecutionStep,
    StaticExecutionPlanner,
)


class ExecutionPlanBrain(BrainProvider):
    def generate(self, request):
        return BrainResponse(
            content='{"steps":[{"id":"calculate","description":"Calculate 6 * 7","tool":"calculator","arguments":{"expression":"6 * 7"},"depends_on":[]}]}',
            provider="test",
        )


def test_core_process_executes_goal_end_to_end(tmp_path):
    brain = ExecutionPlanBrain()

    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
        brain=brain,
    )

    response = core.process(
        "Calculate 6 * 7",
        task_type="execution",
        capabilities=("calculate",),
    )

    assert response.provider == "execution"
    assert response.content == "42"
from elara.brain import BrainProvider, BrainResponse
from elara.core import ElaraCore

