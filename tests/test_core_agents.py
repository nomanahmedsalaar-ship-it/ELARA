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

    assert core.execution_planning_service is None
    assert core.agent_orchestrator is None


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
